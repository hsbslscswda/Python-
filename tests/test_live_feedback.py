"""Boundaries derived from reported failures. These do not establish live acceptance."""

from dataclasses import replace

import numpy as np
import pytest
from test_seated_spells import hand_frame, water_ball
from test_v044_regressions import bracket, scaling

from mirror_moon.domain import Shape, SpellView
from mirror_moon.features import classify
from mirror_moon.pipeline import FramePacket, ScenePacket
from mirror_moon.render import RenderState


def test_single_hand_cancel_then_confirm():
    water = water_ball()
    for i in range(24):
        shape = Shape.FIST if 10 <= i < 18 else Shape.OPEN
        view, events = water.update(hand_frame(0.6 + i * 0.05, shape, None))
        assert not events and water.has_orb
    for i in range(10):
        view, events = water.update(hand_frame(1.8 + i * 0.05, Shape.FIST, None))
    assert [e[0] for e in events] == ["water_launch"] and not water.has_orb


@pytest.mark.parametrize("side", [0, 1])
def test_handoff_in_either_direction_only_after_grace(side):
    w = scaling()
    for j in range(14):
        f = bracket(1.4 + j * 0.04)
        arms = list(f.arms)
        arms[side] = replace(arms[side], hand_valid=False, tracked=False)
        view, events = w.update(replace(f, arms=tuple(arms)))
        assert not events
        if j < 4:
            assert view.state == "SCALING"
            assert view.center == pytest.approx((600, 320), abs=2)
    other = arms[1 - side]
    assert not w.scaling and view.caster == other.side
    assert view.center[0] == pytest.approx(other.palm[0], abs=2)
    assert view.center[1] < other.palm[1] - 1.45 * view.radius


def test_second_hand_can_move_alone_to_resize_without_changing_owner():
    w = scaling()
    original = w.radius
    for i in range(16):
        f = bracket(1.4 + i * 0.04)
        b = replace(f.arms[1], palm=(980, 380), wrist=(980, 380))
        view, events = w.update(replace(f, arms=(f.arms[0], b)))
        assert not events
    assert view.center == pytest.approx((690, 350), abs=1)
    assert w.radius > 1.4 * original
    assert view.caster == "left"


def test_stable_disk_rejects_one_bad_pose_and_tracks_sustained_motion():
    d = RenderState()
    rgb = np.zeros((48, 64, 3), np.uint8)

    def observe(i, x, yaw):
        f = replace(hand_frame(i / 30, valid=True), body_yaw=yaw)
        spell = SpellView(mode="circle", visibility=1.0, center=(x, 340), radius=230, caster="left")
        d.accept(ScenePacket(FramePacket(i, i / 30, 0.0, rgb), f, spell, 0.0, 0.0, "test"))
        return d.scene.spell.center[0], d.scene.features.body_yaw

    assert observe(0, 500, 0) == (500, 0)
    for i in range(1, 21):
        assert observe(i, 500 + (-1) ** i * 3, 0.035 * (-1) ** i) == (500, 0)
    x, yaw = observe(21, 590, 0.8)
    assert abs(x - 500) < 2 and abs(yaw) < 0.03
    for i in range(22, 33):
        x, yaw = observe(i, 590, 0.8)
    assert 580 < x <= 590 and 0.69 < yaw <= 0.8
    d.reset_session()
    assert observe(0, 650, -0.9) == (650, -0.9)


def test_curved_open_fingers_are_not_a_fist():
    points = [(0.0, 0.0)] * 21
    for x, base in zip((-27, -9, 9, 27), (5, 9, 13, 17)):
        points[base] = (x, 70.0)
        points[base + 1] = (x, 92.0)
        points[base + 3] = (x + 18, 113.0)
    assert classify(points, Shape.FIST) == Shape.OPEN
    for base in (5, 9, 13, 17):
        points[base + 3] = (points[base][0], 52.0)
    assert classify(points) == Shape.FIST
    points[8] = (-27.0, 130.0)
    assert classify(points) != Shape.FIST
