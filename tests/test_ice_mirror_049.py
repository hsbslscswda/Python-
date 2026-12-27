"""Occluded reach and resting arms. All coordinates here are constructed."""

import math
from dataclasses import replace

import numpy as np
import pytest
from test_compositing import open_hand
from test_interaction import frame, mirror_frame, open_mirror
from test_tracking_and_diagnostics import hand, observations

from mirror_moon.domain import Shape
from mirror_moon.features import FeatureExtractor
from mirror_moon.interaction import Engine
from mirror_moon.occlusion import hand_matte


def front(i, span=80, depth=None, shape=Shape.OPEN, elbow=False, direction=(0, 0, -1)):
    f = frame(i / 25, support=(360, 300), caster=(640, 250), cast_shape=shape, angle=None)
    arm = replace(
        f.arms[1],
        elbow_visible=elbow,
        upper_valid=elbow,
        forward_reach=depth,
        palm=(642, 213),
        normal=direction,
        palm_scale=span,
        openness=0.93 if shape == Shape.OPEN else 0.0,
    )
    return replace(f, arms=(f.arms[0], arm))


@pytest.mark.parametrize("span,depth", [(80, None), (43, 1.4)])
def test_forward_cast_behind_palm_reaches_full_and_retracts(span, depth):
    e = Engine()
    for i in range(39):
        v, _ = e.update(front(i, span, depth))
    assert v.state == "CAST" and v.intensity == 1.0
    assert not v.control_reliable and "估算" in v.quality
    assert e.circle.controllers["right"].last_good is None
    for i in range(39, 55):
        v, _ = e.update(front(i, 41, 0.33))
    assert 0.28 < v.intensity < 0.45
    for i in range(55, 62):
        v, _ = e.update(front(i, shape=Shape.FIST))
    assert v.state == "READY" and v.intensity == 0


def test_one_big_palm_frame_and_edge_on_palm_cannot_max_out():
    e = Engine()
    for i in range(37):
        v, _ = e.update(front(i, span=96 if i == 25 else 40))
        assert v.intensity < 0.48
    for i in range(37, 57):
        v, _ = e.update(front(i, span=92, direction=(1, 0, 0)))
        assert v.intensity < 0.48


def test_support_can_disappear_after_confirmed_summon():
    e = Engine()
    for i in range(31):
        f = front(i)
        if i >= 7:
            f = replace(
                f, arms=(replace(f.arms[0], hand_valid=False, tracked=False, shape=Shape.UNKNOWN), f.arms[1])
            )
        v, _ = e.update(f)
    assert v.state == "CAST" and v.intensity == 1


def test_occluded_wrist_needs_summon_and_cannot_steal_opposite_hand():
    h, p = observations(only_right=True)
    h.hand_landmarks[0] = hand(784, 225, 1280, 720)
    for joint in (14, 16):
        p.pose_landmarks[0][joint].visibility = 0.02
    assert not FeatureExtractor().extract(h, p, 1280, 720, 0, 0).arm("right").hand_valid
    tracker = FeatureExtractor()
    tracker.ice_caster = "right"
    caster = tracker.extract(h, p, 1280, 720, 0, 0).arm("right")
    assert caster.hand_valid and caster.shape == Shape.OPEN and caster.angle is None
    p.pose_landmarks[0][15].x = 784 / 1280
    p.pose_landmarks[0][15].y = 225 / 720
    fresh = FeatureExtractor()
    fresh.ice_caster = "right"
    f = fresh.extract(h, p, 1280, 720, 0, 0)
    assert f.arm("left").hand_valid and not f.arm("right").hand_valid


def test_pose_depth_is_in_pose_units_only():
    h, p = observations(only_right=True)
    p.pose_landmarks[0][14].visibility = 0.1
    p.pose_world_landmarks[0][16].z = -0.56
    caster = FeatureExtractor().extract(h, p, 1280, 720, 0, 0).arm("right")
    assert caster.forward_reach == pytest.approx(1.4) and caster.angle is None


def resting(i, visible=False, reliable=True):
    f = mirror_frame(0.8 + i * 0.05, 1.9)
    arms = tuple(
        replace(
            a,
            shoulder_confidence=0.98 if reliable else 0.0,
            elbow_confidence=0.12 if reliable else 0.0,
            elbow=(a.shoulder[0] + sign * 68, 381),
            wrist=(a.shoulder[0] + sign * 81, 423),
            wrist_confidence=0.08,
            hand_valid=visible,
            upper_valid=visible,
            tracked=visible,
            elbow_visible=visible,
        )
        for a, sign in zip(f.arms, (-1, 1))
    )
    return replace(f, height=400 if not visible else 720, arms=arms)


@pytest.mark.parametrize("visible", [False, True])
def test_low_splayed_elbows_dismiss_without_waiting_for_wrist_exit(visible):
    e = open_mirror()
    e.mirror.state = "FOLDING"
    for i in range(13):
        v, events = e.update(resting(i, visible))
        assert not events
        if i < 6:
            assert v.visibility == 1.0
        else:
            assert v.visibility == 0.0
    assert v.state == "IDLE"
    for i in range(6):
        v, _ = e.update(mirror_frame(1.5 + i * 0.05, 0.4))
    assert v.state == "SEED"


def test_no_pose_evidence_keeps_original_mirror():
    e = open_mirror()
    for i in range(30):
        v, events = e.update(resting(i, reliable=False))
        assert v.visibility == 1.0 and not events


@pytest.mark.parametrize("angle", [0, 0.71, -0.62, math.pi / 2])
def test_opposing_elbows_continue_to_control_size_and_angle_when_wrists_gone(angle):
    e = open_mirror()
    for i in range(34):
        f = mirror_frame(0.80 + i * 0.05, 1.6)
        span = 90 + 5 * i
        arms = tuple(
            replace(
                a,
                upper_valid=True,
                hand_valid=False,
                tracked=False,
                wrist_confidence=0.0,
                wrist=(501, 699),
                elbow=(
                    a.shoulder[0] + sign * span * math.cos(angle),
                    a.shoulder[1] + sign * span * math.sin(angle),
                ),
            )
            for sign, a in zip((-1, 1), f.arms)
        )
        v, events = e.update(replace(f, arms=arms))
        assert v.visibility == 1.0 and not events
        if i == 6:
            early = v.radius
    assert v.radius > early + 65
    assert abs(v.mirror_angle) > abs(angle) * 0.66 - 0.01


def test_mid_fold_shatter_freezes_progress():
    e = open_mirror()
    e.mirror.transition("FOLDING", 0.8)
    v, _ = e.update(mirror_frame(0.90, 1.6))
    assert 0 < v.fold_progress < 0.5
    e.update(mirror_frame(0.96, 1.1))
    v, events = e.update(mirror_frame(1.03, 0.4))
    assert events[0].kind == "shatter" and 0 < events[0].fold_progress < 1
    assert events[0].fold_progress == v.fold_progress


def test_soft_cuff_keeps_finger_gaps_and_fades_before_background():
    image = np.full((350, 440, 3), 140, np.uint8)
    m = hand_matte(image, [open_hand(100)], soften_cuffs=True)
    assert m[55, 100, 0] < 60
    assert 240 < m[186, 100, 0] and 0 < m[260, 100, 0] < m[232, 100, 0] < 240
    assert m[340, 100, 0] == 0
