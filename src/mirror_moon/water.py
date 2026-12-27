"""Persistent water, direct palm following and bounded 3D ballistic visual simulation.

Monocular metric scale, palm offset and other-person collision are estimates, not measured depth.
"""

import math
from dataclasses import dataclass

from .config import DEFAULTS
from .domain import EffectObject, Shape, SpellView
from .geometry import Hold, arm_lowered, both_arms_dropped_out, distance


def fresh(a):
    return a.hand_valid and a.shape_age <= DEFAULTS.gesture_max_age


class Clap:
    def __init__(self, cfg=DEFAULTS):
        self.cfg, self.previous, self.approach_until = cfg, None, -1e9
        self.opposing_intent = False

    def update(self, f):
        a, b = f.arms
        if not all(fresh(x) for x in (a, b)):
            self.previous = None
            # Contact can hide fingers; only current reliable Pose wrists may
            # complete a previously observed, opposed closing trajectory.
            observed_wrists = all(x.wrist_confidence >= 0.60 and (x.tracked or x.upper_valid) for x in (a, b))
            d = distance(a.pose_wrist or a.wrist, b.pose_wrist or b.wrist) / max(1.0, f.scale)
            if (
                f.valid
                and observed_wrists
                and self.opposing_intent
                and f.timestamp <= self.approach_until
                and d < self.cfg.clap_distance
            ):
                self.approach_until = -1e9
                return True
            return False
        d = distance(a.palm or a.wrist, b.palm or b.wrist) / max(1.0, f.scale)
        opposing = (
            a.normal is None or b.normal is None or sum(x * y for x, y in zip(a.normal, b.normal)) < -0.15
        )
        open_hands = all(x.shape in (Shape.OPEN, Shape.OTHER, Shape.PINCH) for x in (a, b))
        if self.previous:
            stamp, before = self.previous
            dt = f.timestamp - stamp
            if 0 < dt < 0.35 and (before - d) / dt > self.cfg.clap_speed and before > 0.35:
                self.approach_until = f.timestamp + 0.25
                self.opposing_intent = opposing and open_hands
            elif d > before + 0.03:
                self.approach_until = -1e9
        self.previous = f.timestamp, d
        hit = (
            open_hands
            and opposing
            and self.opposing_intent
            and d < self.cfg.clap_distance
            and f.timestamp <= self.approach_until
        )
        if hit:
            self.approach_until = -1e9
        return hit


@dataclass
class Shot:
    position: list
    velocity: list
    radius: float
    born: float
    seed: int


class Water:
    def __init__(self, cfg=DEFAULTS):
        self.cfg, self.hold, self.clap = cfg, Hold(), Clap(cfg)
        self.enabled = False
        self.has_orb = False
        self.owner = None
        self.fists = set()
        self.release_required = set()
        self.fist_times = {}
        self.position, self.velocity = [0.0, 0.0, 2.0], [0.0] * 3
        self.radius = 0.075
        self.shots, self.splashes = [], []
        self.last_t = None
        self.spawned_at = -1e9
        self.recall_at = self.grip_cooldown = self.reopen_cooldown = -1e9
        self.seed = 0
        self.aim = (0.0, 0.0)
        self.aim_time = self.transition_at = -1e9
        self.armed = self.last_pair = False
        self.scaling = False
        self.scaling_grace_until = -1e9
        self.resize_target = None
        self.pinch_span = None
        self.pinch_base_radius = 0.075
        self.last_frame = None
        self.last_single = None
        self.single_lift = self.single_depth = None

    @staticmethod
    def camera(f):
        return f.width * 0.9

    def pause(self, timestamp):
        delta = max(0.0, timestamp - self.last_t) if self.last_t is not None else 0.0
        self.last_t = timestamp
        for shot in self.shots:
            shot.born += delta
        self.splashes = [(stamp + delta, c, r, seed) for stamp, c, r, seed in self.splashes]
        self.recall_at += delta
        self.grip_cooldown += delta
        self.reopen_cooldown += delta
        self.scaling_grace_until += delta
        for side in list(self.fist_times):
            self.fist_times[side] += delta
        self.hold.clear()
        self.armed = False
        self.pinch_span = None
        self.clap.previous = None
        self.clap.approach_until = -1e9

    def project(self, p, f):
        z = max(0.18, p[2])
        k = self.camera(f) / z
        return (f.width / 2 + p[0] * k, f.height / 2 + p[1] * k), k

    def target(self, a, f):
        focal = self.camera(f)
        z = focal * 0.40 / max(50.0, f.scale) if f.valid else focal * 0.08 / max(15.0, a.palm_scale)
        z = max(0.4, min(6.0, z))
        palm = a.palm or a.wrist
        normal = a.normal or (0.0, -0.65, -0.76)
        offset = self.radius + self.cfg.water_palm_offset
        return [
            (palm[0] - f.width / 2) * z / focal + normal[0] * offset,
            (palm[1] - f.height / 2) * z / focal + normal[1] * offset,
            max(0.30, z + normal[2] * offset),
        ]

    def _resize_midpoint(self, a, b, f):
        # Both hands share one estimated depth so projection remains an exact 50/50 screen anchor.
        depth = (self.target(a, f)[2] + self.target(b, f)[2]) * 0.5
        pa, pb = a.palm or a.wrist, b.palm or b.wrist
        focal = self.camera(f)
        return [
            ((pa[0] + pb[0]) * 0.5 - f.width * 0.5) * depth / focal,
            ((pa[1] + pb[1]) * 0.5 - f.height * 0.5) * depth / focal,
            depth,
        ]

    def _remember_aim(self, a, t, dt):
        # Freeze the last *open* palm, not the unstable normal of a clenched fist.
        nx, ny, nz = a.normal or (0.0, 0.0, -1.0)
        if nz > 0:
            nx, ny = -nx, -ny
        # An upturned holding hand also casts toward the lens.
        if abs(ny) > 0.72 or abs(nz) < 0.18:
            nx, ny = 0.0, 0.0

        def axis(v):
            return math.copysign(max(0.0, abs(v) - 0.22), v)

        aim = (axis(nx), axis(ny))
        k = 1.0 if t - self.aim_time > 0.3 else 1.0 - math.exp(-dt * 15)
        self.aim = tuple(v + (x - v) * k for v, x in zip(self.aim, aim))
        self.aim_time = t

    def _aim_direction(self, a, f):
        # Aim at a point on the near plane. Pure -Z from an off-axis hand would
        # travel out the side of the frame under perspective projection.
        origin = self.position
        z = max(0.30, origin[2])
        dx, dy = self.aim
        if f is None:
            return (0.0, 0.0, -1.0)
        focal = self.camera(f)
        dest_x = max(-0.46, min(0.46, dx * 0.85)) * f.width
        dest_y = max(-0.44, min(0.44, dy * 0.95)) * f.height
        ray = [dest_x * 0.25 / focal - origin[0], dest_y * 0.25 / focal - origin[1], 0.25 - z]
        length = math.hypot(*ray)
        return tuple(v / length for v in ray)

    def _observe_release(self, f, cooling):
        # A clenched hand seen during cooldown must visibly relax before it
        # can start a new gesture. Missing landmarks never count as release.
        for arm in f.arms:
            if not fresh(arm):
                continue
            if arm.shape == Shape.FIST and cooling:
                self.release_required.add(arm.side)
            elif arm.shape in (Shape.OPEN, Shape.PINCH) or (
                arm.shape == Shape.OTHER and arm.openness is not None and arm.openness >= 0.35
            ):
                self.release_required.discard(arm.side)

    def _summon_hint(self, t):
        if t < self.reopen_cooldown:
            return f"冷却中 · {self.reopen_cooldown - t:.1f} 秒后再握拳"
        if self.fists:
            remaining = max(self.fist_times[side] for side in self.fists) + 2.2 - t
            return f"已识别握拳 · 请在 {max(0.0, remaining):.1f} 秒内摊开同一只手"
        if self.release_required:
            return "先松开发射时的拳头，再重新握拳、摊开"
        return "任意一手握拳后摊开，召唤悬浮水球"

    def _launch_orb(self, a, center, scale, t, f=None):
        ref_f = f or self.last_frame
        self.position[:2] = [(center[0] - ref_f.width / 2) / scale, (center[1] - ref_f.height / 2) / scale]
        direction = self._aim_direction(a, ref_f)
        velocity = [d * self.cfg.water_launch_speed for d in direction]
        self.seed += 1
        spawn_pos = self.position.copy()
        self.shots.append(Shot(spawn_pos, velocity, self.radius, t, self.seed))
        self.shots = self.shots[-8:]
        # Once launched, the orb flies away and does NOT auto-respawn in place after 0.85s!
        # A fresh FIST -> OPEN gesture is required to summon the next water orb.
        self.has_orb = False
        self.recall_at = float("inf")
        self._observe_release(ref_f, cooling=True)
        self.grip_cooldown = t + 0.75
        self.reopen_cooldown = t + self.cfg.water_reopen_cooldown
        self.armed = False
        self.fists.clear()
        self.fist_times.clear()
        self.pinch_span = None
        self.scaling = False
        self.scaling_grace_until = -1e9
        self.hold.clear()
        self.resize_target = None
        return ("water_launch", (center,), 1.0)

    def update(self, f):
        self.last_frame = f
        t, events = f.timestamp, []
        dt = min(0.20, max(0.0, t - self.last_t)) if self.last_t is not None else 0.0
        if self.last_t is not None and t - self.last_t > self.cfg.max_gap:
            self.hold.clear()
            self.armed = False
            self.scaling_grace_until = -1e9
            self.clap.previous = None
        self.last_t = t
        if not self.has_orb:
            self._observe_release(f, t < self.reopen_cooldown)
        if self.enabled and self.clap.update(f):
            self._observe_release(f, cooling=True)
            self.enabled = False
            self.has_orb = False
            self.shots.clear()
            self.splashes.clear()
            self.fists.clear()
            self.fist_times.clear()
            self.hold.clear()
            self.pinch_span = None
            self.scaling = False
            self.scaling_grace_until = -1e9
            self.reopen_cooldown = t + self.cfg.water_reopen_cooldown
            return SpellView(mode="water", state="OFF", hint="水球已拍散；握拳再摊开重新召唤"), [
                ("water_close", (), 0.0)
            ]
        # Auto-dissolve when BOTH arms are lowered downward out of frame (excluding wide-span casting)
        if self.enabled and self.hold.ready(
            "lowered_close", both_arms_dropped_out(f), t, self.cfg.lowered_close_hold
        ):
            self._observe_release(f, cooling=True)
            if self.has_orb:
                center, scale = self.project(self.position, f)
                lev_center = center
                self.seed += 1
                self.splashes.append((t, lev_center, max(45.0, self.radius * scale * 1.45), self.seed))
            self.enabled = False
            self.has_orb = False
            self.shots.clear()
            self.fists.clear()
            self.fist_times.clear()
            self.hold.clear()
            self.pinch_span = None
            self.scaling = False
            self.scaling_grace_until = -1e9
            self.reopen_cooldown = t + self.cfg.water_reopen_cooldown
            events.append(("water_close", (), 0.0))

        # Intentional summon: only when no held orb exists and after post-close/post-launch cooldown.
        # Requires a fresh FIST followed within 2.2s by a genuine OPEN palm (never relaxed OTHER!).
        if (not self.enabled or not self.has_orb) and t >= self.reopen_cooldown:
            for a in f.arms:
                not_lowered = not (f.valid and arm_lowered(a, f))
                is_summon_fist = (
                    fresh(a)
                    and not_lowered
                    and a.side not in self.release_required
                    and a.shape == Shape.FIST
                    and (a.openness is None or a.openness < 0.28)
                )
                if self.hold.ready(a.side + "fist", is_summon_fist, t, self.cfg.gesture_hold):
                    self.fists.add(a.side)
                    self.fist_times[a.side] = t
                fist_recent = a.side in self.fists and (t - self.fist_times.get(a.side, -1e9) <= 2.2)
                if not fist_recent:
                    self.fists.discard(a.side)
                is_summon_open = (
                    fist_recent
                    and fresh(a)
                    and not_lowered
                    and a.shape == Shape.OPEN
                    and (a.openness is None or a.openness >= 0.45)
                )
                if self.hold.ready(a.side + "open", is_summon_open, t, self.cfg.gesture_hold):
                    self.enabled, self.has_orb, self.owner = True, True, a.side
                    self.radius = 0.075
                    self.position, self.velocity = self.target(a, f), [0.0] * 3
                    self.last_single = self.single_lift = self.single_depth = None
                    self.last_pair = False
                    self.transition_at = -1e9
                    self.aim_time = -1e9
                    self.armed = False
                    self.spawned_at = t
                    self.pinch_span = None
                    self.pinch_base_radius = 0.075
                    self.scaling = False
                    self.scaling_grace_until = -1e9
                    self.recall_at = -1e9
                    self.fists.clear()
                    self.fist_times.clear()
                    events.append(("water_open", (a.palm or a.wrist,), 1.0))
                    break
        if not self.enabled:
            self.splashes = [s for s in self.splashes if t - s[0] < 1.05][-8:]
            splash_objs = tuple(
                EffectObject(3, center, radius, t - stamp, seed=seed)
                for stamp, center, radius, seed in self.splashes
            )
            return SpellView(
                mode="water",
                state="OFF",
                visibility=1.0 if splash_objs else 0.0,
                objects=splash_objs,
                hint=self._summon_hint(t),
            ), events
        a, b = f.arm(self.owner), f.arm("right" if self.owner == "left" else "left")
        held = self.has_orb and t >= self.recall_at

        def visible(arm):
            return fresh(arm) and not (f.valid and arm_lowered(arm, f))

        def open_hand(arm):
            return visible(arm) and arm.shape in (Shape.OPEN, Shape.PINCH)

        # Acquire a pair once. Track the palms until one really leaves, without
        # retesting the ball-to-hand distance as the user changes the radius.
        was_pair = self.pinch_span is not None
        pair = held and open_hand(a) and open_hand(b)
        if held and was_pair:
            pair = all(visible(h) and h.shape not in (Shape.FIST, Shape.UNKNOWN) for h in (a, b))
        ready = self.hold.ready("resize", pair, t, 0.08)
        self.scaling = False
        if pair and (was_pair or ready):
            span = distance(a.palm or a.wrist, b.palm or b.wrist)
            if not was_pair:
                self.pinch_span = max(span, 36.0)
                self.pinch_base_radius = self.radius
            self.scaling_grace_until = t + 0.22
            self.resize_target = self._resize_midpoint(a, b, f)
            ratio = span / self.pinch_span
            desired = max(0.045, min(0.58, self.pinch_base_radius * ratio**1.18))
            self.radius += (desired - self.radius) * (1 - math.exp(-dt * 24))
            self.scaling = True
        elif held and was_pair and t <= self.scaling_grace_until:
            self.scaling = True
        else:
            self.pinch_span = None
            self.resize_target = None
            # Only an established two-hand gesture grants the remaining palm ownership.
            if held and was_pair and not visible(a) and open_hand(b):
                a, b = b, a
                self.owner = a.side

        if held:
            target = list(self.position)
            if self.scaling:
                target = list(self.resize_target)
                self.last_single = self.single_lift = self.single_depth = None
            elif fresh(a):
                # A downward sweep of an already held orb is still motion.
                # Keep the stricter gesture gates below for launching/resizing.
                px, py = a.palm or a.wrist
                focal = self.camera(f)
                estimate = self.target(a, f)[2]
                if self.single_depth is None:
                    self.single_depth = estimate
                # Do not convert noisy palm tilt or a pose/hands-only switch
                # into a simultaneous leap in screen height and diameter.
                limit = self.single_depth * dt * 0.95
                self.single_depth += max(
                    -limit, min(limit, (estimate - self.single_depth) * (1.0 - math.exp(-dt * 6.0)))
                )
                k = focal / self.single_depth
                lift = max(38.0, self.radius * k * 1.90, a.palm_scale * 1.65)
                if self.single_lift is None:
                    self.single_lift = lift
                change = (lift - self.single_lift) * (1.0 - math.exp(-dt * 7.0))
                cap = dt * max(85.0, self.single_lift * 0.85)
                self.single_lift += max(-cap, min(cap, change))
                y = max(min(py, self.radius * k * 0.65), py - self.single_lift)
                target = [(px - f.width / 2) / k, (y - f.height / 2) / k, self.single_depth]
                self.last_single = (t, a.pose_wrist or a.wrist, px, y)
            elif self.last_single and a.tracked and a.pose_wrist is not None and a.wrist_confidence >= 0.60:
                # A short bridge moves only the image. It cannot arm or fire.
                stamp, wrist, x, y = self.last_single
                if 0 < t - stamp <= 0.18 and distance(wrist, a.pose_wrist) < 0.70 * f.scale:
                    k = self.camera(f) / self.single_depth
                    target = [
                        (x + a.pose_wrist[0] - wrist[0] - f.width / 2) / k,
                        (y + a.pose_wrist[1] - wrist[1] - f.height / 2) / k,
                        self.single_depth,
                    ]
            # Fast tracking filter; separate handoff easing, no second spring.
            if self.scaling != self.last_pair:
                self.transition_at = t
                self.last_pair = self.scaling
            rate = 18.0 if t - self.transition_at < 0.14 else 46.0 if self.scaling else 82.0
            alpha = 1.0 - math.exp(-rate * dt)
            if t == self.spawned_at:
                alpha = 1.0
            for i in range(3):
                delta = (target[i] - self.position[i]) * alpha
                self.position[i] += delta
                self.velocity[i] = delta / max(dt, 0.008)

        # Approaching a wrist, posing or squeezing with both hands never launches.
        # A fresh solo open palm must precede an unbroken, fully closed fist.
        solo = held and not self.scaling and not pair and visible(a)
        if not solo or was_pair:
            self.armed = False
        if self.hold.ready("solo", solo and a.shape == Shape.OPEN, t, 0.12):
            self.armed = True
        if solo and a.shape == Shape.OPEN:
            self._remember_aim(a, t, dt)
        fist = (
            solo
            and self.armed
            and a.shape == Shape.FIST
            and (a.openness is None or a.openness < 0.18)
            and t - self.spawned_at >= 0.50
            and t > self.grip_cooldown
        )
        if not fist and t - self.aim_time > 0.32:
            self.armed = False
        firing = self.hold.ready("fist_launch", fist, t, self.cfg.water_launch_hold)
        if firing:
            center, scale = self.project(self.position, f)
            events.append(self._launch_orb(a, center, scale, t, f))
            self.armed = held = False

        previous_positions = {id(shot): list(shot.position) for shot in self.shots}
        steps = max(1, math.ceil(dt / (1 / 90)))
        step = dt / steps
        for _ in range(steps):
            for shot in self.shots:
                if shot.born == t:
                    continue
                shot.velocity[1] += self.cfg.water_gravity * step
                for i in range(3):
                    shot.position[i] += shot.velocity[i] * step
        objects = []
        if held:
            center, scale = self.project(self.position, f)
            objects.append(
                EffectObject(
                    1,
                    center,
                    self.radius * scale,
                    t,
                    velocity=(self.velocity[0] * scale, self.velocity[1] * scale),
                    depth=self.position[2],
                )
            )
        alive = []
        for shot in self.shots:
            center, scale = self.project(shot.position, f)
            hit = shot.position[2] < 0.25
            before = previous_positions[id(shot)]
            hit_position = list(shot.position)
            if hit:
                alpha = max(0.0, min(1.0, (before[2] - 0.25) / max(1e-6, before[2] - shot.position[2])))
                hit_position = [x + (y - x) * alpha for x, y in zip(before, shot.position)]
            for left, top, right, bottom, shoulder in f.people:
                target_z = self.camera(f) * 0.4 / max(30.0, shoulder)
                low, high = sorted((before[2], shot.position[2]))
                if low - shot.radius - 0.30 <= target_z <= high + shot.radius + 0.30:
                    dz = shot.position[2] - before[2]
                    if abs(dz) > 1e-6:
                        candidates_alpha = (max(0.0, min(1.0, (target_z - before[2]) / dz)),)
                    else:
                        candidates_alpha = (0.0, 0.5, 1.0)
                    for alpha in candidates_alpha:
                        contact = [x + (y - x) * alpha for x, y in zip(before, shot.position)]
                        pixel, k = self.project(contact, f)
                        pad = shot.radius * k
                        if left - pad <= pixel[0] <= right + pad and top - pad <= pixel[1] <= bottom + pad:
                            hit = True
                            hit_position = contact
                            break
                    if hit:
                        break
            if hit or t - shot.born > 4.0:
                center, scale = self.project(hit_position, f)
                impact_center = (max(0.0, min(f.width, center[0])), max(0.0, min(f.height, center[1])))
                radius = min(f.height * 0.7, max(45.0, shot.radius * scale * 1.5))
                self.splashes.append((t, impact_center, radius, shot.seed))
                events.append(("water_hit", (impact_center,), 1.0))
            else:
                alive.append(shot)
                objects.append(
                    EffectObject(
                        2,
                        center,
                        shot.radius * scale,
                        t - shot.born,
                        velocity=tuple(
                            (
                                shot.velocity[j]
                                - shot.velocity[2] * shot.position[j] / max(0.25, shot.position[2])
                            )
                            * scale
                            for j in (0, 1)
                        ),
                        depth=shot.position[2],
                        seed=shot.seed,
                    )
                )
        self.shots = alive
        self.splashes = [s for s in self.splashes if t - s[0] < 1.1][-8:]
        for stamp, center, radius, seed in self.splashes:
            objects.append(EffectObject(3, center, radius, t - stamp, seed=seed))
        lev_c, proj_s = self.project(self.position, f)
        hint = self._summon_hint(t)
        if held:
            hint = (
                "双掌取中 · 拉开放大，靠近缩小，移开一手交给另一手"
                if self.scaling
                else "双手摊开缩放 · 单手握紧 0.45 秒发射，松手取消"
            )
            if fist:
                left = max(0.0, self.cfg.water_launch_hold - (t - self.hold.starts["fist_launch"]))
                hint = f"发射倒计时 {left:.2f} 秒 · 现在松开可取消"
        return SpellView(
            mode="water",
            state="SCALING" if self.scaling else "HELD" if held else "FLYING",
            visibility=1.0 if (held or objects) else 0.0,
            intensity=1.0 if (held or objects) else 0.0,
            center=lev_c,
            radius=self.radius * proj_s,
            caster=self.owner,
            objects=tuple(objects[-12:]),
            hint=hint,
            quality="水球持续保留；大开合或暂时遮挡不会消失",
        ), events
