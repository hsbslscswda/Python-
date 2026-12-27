"""Observed-sequence regressions for the user-authorized v0.4.3 rules."""

from dataclasses import replace

import pytest
from test_interaction import mirror_frame, open_mirror
from test_seated_spells import hand_frame, water_ball

from mirror_moon.domain import Shape
from mirror_moon.fire import Fire


def dropped(t):
    f = mirror_frame(t, 1.0, both=False)
    return replace(
        f,
        arms=tuple(
            replace(
                a,
                hand_valid=False,
                upper_valid=True,
                elbow=(a.shoulder[0], 500.0),
                wrist=(a.shoulder[0], 820.0),
            )
            for a in f.arms
        ),
    )


@pytest.mark.parametrize("kind", ["mirror", "water"])
def test_downward_exit_requires_uninterrupted_observed_030_seconds(kind):
    obj = open_mirror() if kind == "mirror" else water_ball()
    for t in (0.85, 0.95, 1.05):
        obj.update(dropped(t))
    obj.update(mirror_frame(1.10, 1.6))
    for t in (1.15, 1.25, 1.35, 1.44):
        view, _ = obj.update(dropped(t))
        assert view.state not in ("CLOSING", "OFF")
    view, _ = obj.update(dropped(1.46))
    assert view.state in ("CLOSING", "OFF")


@pytest.mark.parametrize("kind", ["mirror", "water"])
def test_unknown_body_does_not_become_a_downward_exit(kind):
    obj = open_mirror() if kind == "mirror" else water_ball()
    for i in range(15):
        view, _ = obj.update(replace(dropped(0.85 + i * 0.1), valid=False))
        assert view.state not in ("CLOSING", "OFF", "IDLE")


@pytest.mark.parametrize("kind", ["mirror", "water"])
def test_missing_input_gap_cannot_finish_downward_exit(kind):
    obj = open_mirror() if kind == "mirror" else water_ball()
    obj.update(dropped(0.85))
    obj.update(dropped(1.0))
    view, _ = obj.update(dropped(3.0))
    assert view.state not in ("CLOSING", "OFF", "IDLE")


def test_partial_fist_alone_never_arms_a_flame():
    fire = Fire()
    for i in range(25):
        f = hand_frame(i * 0.1, Shape.FIST, None)
        fire.update(replace(f, arms=(replace(f.arms[0], openness=0.31), f.arms[1])))
        assert not fire.hands["left"].unlocked and not fire.hands["right"].unlocked


@pytest.mark.parametrize("radius", [0.075, 0.35])
def test_launch_starts_at_exact_levitated_center_after_resizing(radius):
    w = water_ball()
    w.radius = radius
    f = hand_frame(0.6, Shape.OPEN, None, normal=(0, 0, -1))
    view, _ = w.update(f)
    center, scale = w.project(w.position, f)
    center = (center[0], center[1] - max(20.0, radius * scale * 1.25))
    w._launch_orb(f.arms[0], center, scale, f.timestamp)
    projected, _ = w.project(w.shots[-1].position, f)
    assert projected == pytest.approx(center)


def test_other_support_never_changes_single_hand_anchor_or_size():
    w = water_ball()
    radius = w.radius
    for i in range(15):
        f = hand_frame(0.6 + i * 0.05, Shape.OPEN, Shape.OTHER)
        a = replace(f.arms[0], palm=(450, 300), wrist=(450, 300))
        b = replace(f.arms[1], palm=(650 + i * 8, 300), wrist=(650 + i * 8, 300))
        view, events = w.update(replace(f, arms=(a, b)))
        assert view.state == "HELD" and not w.scaling and not events
        assert w.radius == radius


@pytest.mark.parametrize("kind", ["mirror", "water"])
def test_low_in_frame_rest_dismisses_only_mirror(kind):
    obj = open_mirror() if kind == "mirror" else water_ball()
    for i in range(12):
        f = dropped(0.85 + i * 0.05)
        f = replace(f, arms=tuple(replace(a, wrist=(a.wrist[0], 640.0)) for a in f.arms))
        view, _ = obj.update(f)
        if kind == "water" or i < 6:
            assert view.state not in ("CLOSING", "OFF", "IDLE")
        else:
            assert view.visibility == 0.0


def test_water_wide_scaling_never_snaps_to_single_hand_or_oscillates():
    w = water_ball()
    centers_x = []
    for i in range(28):
        t = 0.6 + i * 0.04
        half_span = 60.0 + i * 10.0
        shape_b = Shape.OTHER if i in (10, 11, 18, 19) else Shape.OPEN
        f = hand_frame(t, Shape.OPEN, shape_b, valid=True)
        a = replace(
            f.arms[0],
            palm=(640.0 - half_span, 320.0),
            wrist=(640.0 - half_span, 320.0),
            normal=(1.0, 0.0, 0.0),
            upper_valid=True,
        )
        b = replace(
            f.arms[1],
            palm=(640.0 + half_span, 320.0),
            wrist=(640.0 + half_span, 320.0),
            normal=(-1.0, 0.0, 0.0),
            upper_valid=True,
        )
        view, events = w.update(replace(f, arms=(a, b)))
        assert not any(e[0] == "water_launch" for e in events)
        if i >= 4:
            assert w.scaling and view.state == "SCALING"
            centers_x.append(view.objects[0].center[0])
    assert w.radius > 0.30
    assert all(abs(cx - 640.0) < 48.0 for cx in centers_x[-10:])


@pytest.mark.parametrize("nx", [-0.65, 0.0, 0.65])
def test_water_freezes_open_palm_aim_and_reaches_visible_target(nx):
    w = water_ball()
    hits = []
    for i in range(45):
        shape = Shape.OPEN if i < 14 else Shape.FIST
        normal = (nx, 0.0, -0.76) if shape == Shape.OPEN else (-1.0, 0.0, 0.0)
        f = hand_frame(0.6 + i * 0.05, shape, None, valid=True, normal=normal)
        _, events = w.update(f)
        hits += [e[1][0] for e in events if e[0] == "water_hit"]
    assert len(hits) == 1
    x, y = hits[0]
    assert 0 < x < f.width and y == pytest.approx(f.height / 2, abs=1)
    if nx == 0:
        assert x == pytest.approx(f.width / 2, abs=1)
    else:
        assert (x - f.width / 2) * nx > 0


def test_water_never_auto_respawns_after_launch_or_relaxed_other_hand():
    w = water_ball()
    f0 = hand_frame(0.6, Shape.OPEN, None, valid=True, normal=(0.0, 0.0, -1.0))
    w.update(f0)
    center, scale = w.project(w.position, f0)
    w._launch_orb(f0.arms[0], center, scale, 0.6, f0)
    assert not w.has_orb

    for t in (0.9, 1.2, 1.6, 2.5, 4.8):
        view, events = w.update(hand_frame(t, Shape.OPEN, None, valid=True))
        assert not w.has_orb
        assert not any(o.kind == 1 for o in view.objects)
        assert not any(e[0] == "water_open" for e in events)

    for t, sh in [(5.2, Shape.FIST), (5.4, Shape.FIST), (5.6, Shape.OTHER), (5.8, Shape.OTHER)]:
        view, events = w.update(hand_frame(t, sh, None, valid=True))
        assert not w.has_orb and not any(e[0] == "water_open" for e in events)

    for t, sh in [(6.0, Shape.FIST), (6.2, Shape.FIST), (6.35, Shape.OPEN), (6.55, Shape.OPEN)]:
        view, events = w.update(hand_frame(t, sh, None, valid=True))
    assert w.enabled and w.has_orb and w.radius == 0.075
    assert any(o.kind == 1 for o in view.objects)


def test_sideways_torso_rotation_produces_frontal_facing_yaw():
    from types import SimpleNamespace as NS

    from test_tracking_and_diagnostics import observations

    from mirror_moon.features import FeatureExtractor

    hands, pose = observations()
    ext = FeatureExtractor()
    frontal = ext.extract(hands, pose, 1280, 720, 0.0, 0)
    assert frontal.body_yaw == 0.0

    for step in range(1, 8):
        hands_s, pose_s = observations()
        ps = pose_s.pose_landmarks[0]
        ws = pose_s.pose_world_landmarks[0]
        ps[11] = NS(**vars(ps[11]))
        ps[12] = NS(**vars(ps[12]))
        ps[0] = NS(**vars(ps[0]))
        ws[11] = NS(**vars(ws[11]))
        ws[12] = NS(**vars(ws[12]))
        ps[11].x = 0.45
        ps[12].x = 0.55
        ps[12].visibility = 0.42
        ps[0].x = 0.43
        ws[11].z = -0.14
        ws[12].z = 0.14
        ws[11].x = -0.09
        ws[12].x = 0.09
        sideways = ext.extract(hands_s, pose_s, 1280, 720, step * 0.05, step)
    assert sideways.body_yaw is not None and sideways.body_yaw > 0.48
