"""Constructed motion checks. Neither a camera benchmark nor human acceptance."""

import math
from dataclasses import replace

import numpy as np
import pytest
from test_interaction import frame
from test_seated_spells import hand_frame, water_ball
from test_tracking_and_diagnostics import hand, observations

from mirror_moon.domain import EffectObject, Shape, SpellView
from mirror_moon.features import FeatureExtractor
from mirror_moon.pipeline import FramePacket, ScenePacket
from mirror_moon.render import RenderState


def packet(f, v):
    return ScenePacket(
        FramePacket(f.frame_id, f.timestamp, 0.0, np.zeros((10, 10, 3), np.uint8)),
        f,
        v,
        0.0,
        f.timestamp,
        "test",
    )


def observe(d, i, center, yaw, r=220, valid=True, dt=0.05):
    f = replace(frame(i * dt), body_yaw=yaw, valid=valid)
    d.accept(packet(f, SpellView(mode="circle", visibility=1.0, center=center, radius=r, caster="right")))
    d.interpolated_view(f.timestamp)
    return d.scene.spell.center, d.scene.spell.radius, d.scene.features.body_yaw


@pytest.mark.parametrize("hz", [15, 30, 60])
def test_torso_lock_does_not_creep_with_noise_or_a_two_sample_outlier(hz):
    d = RenderState()
    for i in range(hz * 4):
        bad = i in (9, 10)
        pose = observe(
            d,
            i,
            (600 + math.sin(i * 0.69) * 9 + (55 if bad else 0), 360 + 7 * math.sin(i * 0.48)),
            0.18 * math.sin(i * 0.35),
            220 + 12 * math.sin(i * 0.3),
            dt=1 / hz,
        )
        assert pose == ((600.0, 360.0), 220.0, 0.0)


def test_invalid_pose_and_reacquired_spike_do_not_move_the_disk():
    d = RenderState()
    observe(d, 0, (650, 350), 0.0)
    for i in range(1, 11):
        assert observe(d, i, (350, 200), 1.0, 130, valid=False) == ((650, 350), 220, 0.0)
    assert observe(d, 11, (350, 200), 1.0, 130) == ((650, 350), 220, 0.0)
    for i in range(12, 40):
        pose = observe(d, i, (720, 350), 0.78)
    assert math.dist(pose[0], (720, 350)) < 5 and abs(pose[2] - 0.78) < 0.06


def test_head_motion_does_not_steer_ice():
    tr = FeatureExtractor()
    for i in range(22):
        h, p = observations()
        p.pose_landmarks[0][0].x = 0.5 + 0.10 * math.sin(i * 0.45)
        p.pose_landmarks[0][0].y = 0.09
        f = tr.extract(h, p, 1280, 720, i / 20, i)
        assert f.body_yaw == 0.0


def test_swapping_shoulder_order_keeps_same_screen_heading():
    angles = []
    for swap in (False, True):
        h, p = observations()
        w = p.pose_world_landmarks[0]
        w[11].z, w[12].z = -0.14, 0.14
        if swap:
            for data in (w, p.pose_landmarks[0]):
                data[11], data[12] = data[12], data[11]
        angles.append(FeatureExtractor().extract(h, p, 1280, 720, 0, 0).body_yaw)
    assert angles[0] == angles[1] and angles[0] > 0.48


def test_single_low_palm_still_follows_and_never_launches():
    w = water_ball()
    for i in range(12):
        f = hand_frame(0.6 + i * 0.05, Shape.OPEN, None, True)
        x = 430 + i * 16
        a = replace(f.arms[0], wrist=(x, 550), palm=(x, 540))
        v, events = w.update(replace(f, arms=(a, f.arms[1])))
        assert not events and v.state == "HELD" and abs(v.center[0] - x) < 1
    assert not w.armed


def test_follow_missing_palm_by_same_wrist_briefly_only():
    w = water_ball()
    f = hand_frame(0.6, Shape.OPEN, None)
    a = replace(f.arms[0], pose_wrist=(500.0, 320.0))
    v, _ = w.update(replace(f, arms=(a, f.arms[1])))
    for i in range(1, 10):
        lost = replace(a, hand_valid=False, pose_wrist=(500 + 12 * i, 320), shape=Shape.FIST)
        v, events = w.update(replace(f, timestamp=0.60 + i * 0.05, arms=(lost, f.arms[1])))
        assert abs(v.center[0] - (500 + min(3, i) * 12)) < 1.0
        assert not events and not w.armed


def test_single_hand_motion_follows_new_trusted_wrist_after_large_sweep():
    tr = FeatureExtractor()
    h, p = observations(only_right=True)
    tr.water_owner = "right"
    tr.extract(h, p, 1280, 720, 0, 0)
    h.hand_landmarks[0] = hand(330, 240, 1280, 720)
    p.pose_landmarks[0][16].x = 330 / 1280
    p.pose_landmarks[0][16].y = 240 / 720
    v = tr.extract(h, p, 1280, 720, 0.06, 1)
    assert v.arm("right").hand_valid and not v.arm("left").hand_valid


def test_paint_moves_actual_object_between_two_samples_and_stops_at_target_on_loss():
    d = RenderState()
    for i in range(5):
        f = hand_frame(1.0 + i * 0.06, Shape.OPEN, None, True)
        center = (420 + 24 * i, 160.0)
        v = SpellView(
            mode="water",
            state="HELD",
            center=center,
            caster="left",
            visibility=1.0,
            objects=(EffectObject(1, center, 50),),
        )
        d.accept(packet(f, v))
        positions = []
        for dt in (0, 0.016, 0.032, 0.048):
            painted = d.interpolated_view(f.timestamp + dt)
            assert painted.center == painted.objects[0].center
            positions.append(painted.center[0])
        if i:
            assert positions[0] < positions[1] < positions[2] < positions[3]
            assert min(positions) >= center[0] - 14 and max(positions) <= center[0] + 9
        assert d.scene.spell == v
    assert d.interpolated_view(f.timestamp + 0.21).center == center
    shot = replace(v, state="FLYING", objects=(EffectObject(2, center, 50),))
    d.accept(packet(replace(f, timestamp=1.31), shot))
    assert d.interpolated_view(1.32) == shot


def test_direction_of_front_palm_is_stable_through_normal_sign_flip():
    d = RenderState()
    for i in range(10):
        f = frame(i * 0.04)
        sign = 1 if i % 2 else -1
        a = replace(f.arms[1], normal=(0.64 * sign, 0.0, -0.77 * sign))
        d.accept(
            packet(replace(f, arms=(f.arms[0], a)), SpellView(visibility=1.0, caster="right", radius=200))
        )
        assert d.direction[0] > 0.60 and d.direction[2] < -0.70
