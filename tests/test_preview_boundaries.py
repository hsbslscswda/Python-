"""User-visible transitions with no camera, model startup or native window."""

import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication
from test_seated_spells import hand_frame, water_ball

from mirror_moon import app
from mirror_moon.demo import sample
from mirror_moon.domain import Shape, SpellView
from mirror_moon.pipeline import FramePacket, Pipeline, ScenePacket


def test_launch_fist_cannot_cross_cooldown_and_resummon():
    water = water_ball()
    events = []
    for i in range(6, 28):
        shape = Shape.OPEN if i < 11 or i >= 24 else Shape.FIST
        _, emitted = water.update(hand_frame(i / 10, shape, None))
        events.extend(e[0] for e in emitted)
    assert events.count("water_launch") == 1
    assert "water_open" not in events and not water.has_orb
    for t in (2.8, 3.0, 3.1, 3.3):
        water.update(hand_frame(t, Shape.FIST if t < 3.1 else Shape.OPEN, None))
    assert water.has_orb


@pytest.fixture
def window(monkeypatch, tmp_path):
    qt = QApplication.instance() or QApplication([])
    monkeypatch.setattr(app, "Audio", Mock())
    monkeypatch.setattr(app, "user_dir", lambda: tmp_path)
    monkeypatch.setattr(Pipeline, "start", lambda self: None)
    options = SimpleNamespace(
        demo=False,
        compat=True,
        mode="circle",
        video=None,
        camera=0,
        autostart=False,
        quit_after=None,
        metrics=None,
        screenshot=None,
        screenshot_after=None,
        record_features=None,
        diagnostics=False,
    )
    w = app.Window(options)
    w.timer.stop()
    w.start_pipeline(0, auto=True)
    w.data.scene = object()
    yield w
    qt.removeEventFilter(w)
    w.deleteLater()
    qt.processEvents()


@pytest.mark.parametrize("paused", [True, False])
def test_escape_restores_precalibration_state(window, paused):
    if paused:
        window.pause_clicked()
    window.begin_calibration()
    assert window.pipeline.controls.paused
    window.cancel()
    assert window.calibration is None
    assert window.paused == window.pipeline.controls.paused == paused


@pytest.mark.parametrize("action", ["switch", "stop", "mode"])
def test_calibration_never_continues_into_another_session_or_spell(window, action):
    window.begin_calibration()
    window.data.image = object()
    window.stage.mirror_patch = object()
    window.stage.mesh_event = 2
    window.data.display_radius = 120
    window.data.data_ages.append(100)
    if action == "mode":
        window.mode.setCurrentIndex(3)
        assert not window.pipeline.controls.paused
    else:
        if action == "stop":
            window.stop_preview()
        else:
            window.start_pipeline(1)
        assert window.data.scene is None and window.data.image is None
        assert window.data.display_radius is None and not window.data.data_ages
        assert window.stage.mirror_patch is None and window.stage.mesh_event is None
    assert window.calibration is None


def test_disconnect_drops_last_image_and_aborts_calibration(window):
    now = time.perf_counter()
    rgb, features = sample(0, now, 1, "circle")
    frame = FramePacket(1, now, 0, rgb)
    scene = ScenePacket(frame, features, SpellView(), 1, now, "test")
    window.data.scene = None
    window.pipeline.scenes.publish(scene)
    window.tick()
    assert window.data.scene is not None
    window.begin_calibration()
    window.pipeline.status = "摄像头已断开"
    window.pipeline.stop_event.set()
    for _ in range(3):
        window.tick()
        assert window.data.scene is None and window.data.image is None
        assert window.calibration is None
        assert window.hint.text() == window.pipeline.status


def test_calibration_does_not_unpause_mid_sample(window):
    window.begin_calibration()
    window.start_clicked()
    window.pause_clicked()
    assert window.pipeline.controls.paused and window.calibration
    window.begin_calibration()
    assert window.calibration is None and not window.pipeline.controls.paused


def test_cooldown_does_not_block_the_other_hand():
    w = water_ball()
    for i in range(6, 23):
        w.update(hand_frame(i / 10, Shape.OPEN if i < 11 else Shape.FIST, None))
    assert not w.has_orb
    for t in (2.3, 2.5, 2.6, 2.8):
        w.update(hand_frame(t, None, Shape.FIST if t < 2.6 else Shape.OPEN))
    assert w.has_orb and w.owner == "right"


def test_expensive_demo_setup_does_not_skip_first_gesture(monkeypatch):
    from mirror_moon import demo, pipeline

    clock = [101.0]
    frames = []
    original = demo.sample
    original_background = demo.background
    instance = Pipeline(demo=True)
    instance.set_controls(mode="water")

    def warm():
        original_background()
        clock[0] += 1.1
        monkeypatch.setattr(demo, "background", original_background)

    def sample_at(elapsed, timestamp, frame_id, mode):
        frames.append(elapsed)
        return original(elapsed, timestamp, frame_id, mode)

    def step(_seconds):
        clock[0] += 0.05
        if len(frames) == 30:
            instance.stop_event.set()

    monkeypatch.setattr(demo, "background", warm)
    monkeypatch.setattr(demo, "sample", sample_at)
    monkeypatch.setattr(pipeline, "time", SimpleNamespace(perf_counter=lambda: clock[0]))
    monkeypatch.setattr(instance.stop_event, "wait", step)
    instance._demo()
    assert instance.error is None
    assert frames[:2] == pytest.approx([0.0, 0.05])
    assert instance.event_counts["water_open"] == 1


@pytest.mark.parametrize("gap", [False, True])
def test_water_clap_after_a_missing_approach_requires_new_motion(gap):
    # Reproduce the 56.1694 -> 57.2274 s gap in the 120 s synthetic trace.
    # Do not infer the approach from a static contact after a long outage.
    water = water_ball()
    times = [i / 23 for i in range(23 * 6, 23 * 8)]
    if gap:
        times = [t for t in times if t < 6.1694 or t > 7.2274]
        times = sorted([*times, 6.1694, 7.2274])
    emitted = []
    for i, t in enumerate(times):
        _, events = water.update(sample(t, t + 50, i, "water")[1])
        emitted.extend(event[0] for event in events)
    assert emitted.count("water_close") == (0 if gap else 1)
    if gap:
        # A new observed approach is sufficient, with no application reset.
        for i in range(46):
            t = 6 + i / 23
            _, events = water.update(sample(t, t + 52, 100 + i, "water")[1])
            emitted.extend(event[0] for event in events)
        assert emitted.count("water_close") == 1
