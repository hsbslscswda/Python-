"""Two independent hands. No body requirement and no missing-sample-as-fist rule."""

import math

from .config import DEFAULTS
from .domain import EffectObject, Shape, SpellView
from .geometry import Hold


class Flame:
    def __init__(self):
        self.unlocked = self.active = False
        self.fist_at = -1e9
        self.hold = Hold()
        self.last_seen = -1e9
        self.center = (0.0, 0.0)
        self.velocity = (0.0, 0.0)
        self.size = 0.0
        self.born = 0.0
        self.opacity = 0.0


class Fire:
    def __init__(self, cfg=DEFAULTS):
        self.cfg = cfg
        self.hands = {s: Flame() for s in ("left", "right")}
        self.last_t = None

    def update(self, f):
        t, objects, events = f.timestamp, [], []
        dt = max(0.0, t - self.last_t) if self.last_t is not None else 0.0
        if dt > self.cfg.max_gap:
            for flame in self.hands.values():
                flame.hold.clear()
        self.last_t = t
        for arm in f.arms:
            flame = self.hands[arm.side]
            fresh = arm.hand_valid and arm.shape_age <= self.cfg.gesture_max_age
            fraction = arm.openness if arm.openness is not None else (0.0 if arm.shape == Shape.FIST else 1.0)
            fist = fresh and arm.shape == Shape.FIST and fraction < 0.28
            down = fresh and arm.normal is not None and arm.normal[1] > self.cfg.fire_palm_down
            opened = fresh and arm.shape == Shape.OPEN and fraction >= 0.45 and not down
            if flame.hold.ready("fist", fist, t, self.cfg.gesture_hold):
                if flame.active:
                    events.append(("fire_out", (), 0.0))
                if not flame.unlocked:
                    events.append(("fire_unlock", (), 1.0))
                flame.active, flame.unlocked = False, True
                flame.fist_at = t
            if t - flame.fist_at > 2.2:
                flame.unlocked = False
            if flame.hold.ready("down", down and not fist, t, self.cfg.gesture_hold):
                if flame.active:
                    events.append(("fire_out", (), 0.0))
                flame.active = flame.unlocked = False
            if flame.hold.ready("open", opened and flame.unlocked, t, self.cfg.gesture_hold):
                flame.active, flame.unlocked, flame.born = True, False, t
                events.append(("ignite", (arm.palm or arm.wrist,), 1.0))
            if fresh and t-flame.last_seen > self.cfg.fire_loss_hold+self.cfg.fire_loss_fade and flame.born < t:
                flame.active = False
            if fresh:
                raw_palm = arm.palm or arm.wrist
                if arm.shape != Shape.UNKNOWN:
                    width = arm.palm_scale or f.scale * 0.24
                    extent = min(f.height * 0.25, max(32.0, width * 1.42))
                    target_size = extent * (max(0.82, fraction) if opened else max(0.0, min(1.0, fraction)))
                    flame.size = (
                        target_size
                        if flame.size <= 0.5 or dt <= 0
                        else flame.size + (target_size - flame.size) * (1.0 - math.exp(-dt * 18.0))
                    )
                # Levitate the flame clearly ABOVE the palm center so it never sticks to the hand!
                lev_y = max(32.0, flame.size * self.cfg.flame_levitation, arm.palm_scale * 1.85)
                lev_y = min(lev_y, max(0.0, raw_palm[1] - 0.90 * flame.size))
                target_center = (raw_palm[0], raw_palm[1] - lev_y)
                if flame.last_seen < -1e8 or dt <= 0 or dt > 0.25:
                    flame.center = target_center
                    flame.velocity = (0.0, 0.0)
                else:
                    k = 1.0 - math.exp(-dt * 22.0)
                    vx = (target_center[0] - flame.center[0]) / max(0.008, dt)
                    vy = (target_center[1] - flame.center[1]) / max(0.008, dt)
                    flame.velocity = (
                        0.65 * flame.velocity[0] + 0.35 * vx,
                        0.65 * flame.velocity[1] + 0.35 * vy,
                    )
                    flame.center = (
                        flame.center[0] + (target_center[0] - flame.center[0]) * k,
                        flame.center[1] + (target_center[1] - flame.center[1]) * k,
                    )
                flame.last_seen = t
            else:
                flame.velocity = (flame.velocity[0] * 0.85, flame.velocity[1] * 0.85)
            age = t - flame.last_seen
            fade = max(0.0, 1.0 - max(0.0, age - self.cfg.fire_loss_hold) / self.cfg.fire_loss_fade)
            flame.opacity = fade if flame.active else 0.0
            if age > self.cfg.fire_loss_hold + self.cfg.fire_loss_fade:
                flame.active = False
            if flame.active and flame.size > 0.5:
                objects.append(
                    EffectObject(4, flame.center, flame.size, t - flame.born, fade, velocity=flame.velocity)
                )
        ready = any(h.unlocked for h in self.hands.values())
        hint = (
            "握拳或翻掌向下熄灭 · 两只手可分别点火"
            if objects
            else "请在 2.2 秒内摊开同一只手点火"
            if ready
            else "握拳后摊开点火 · 与水球相同"
        )
        return SpellView(
            mode="fire",
            state="BURNING" if objects else "READY" if ready else "LOCKED",
            visibility=float(bool(objects)),
            intensity=float(bool(objects)),
            objects=tuple(objects),
            hint=hint,
            quality="只需手部入画，无需站立或露出身体",
        ), events
