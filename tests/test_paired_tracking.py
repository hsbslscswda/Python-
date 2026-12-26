"""Same-frame concurrency, failure cleanup and recording overhead."""

from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from test_model_loading import model_fixture

from mirror_moon import diagnostics, tracking


@pytest.fixture
def tracker(monkeypatch, tmp_path):
    model_fixture(tmp_path, monkeypatch)
    instance = tracking.Tracker()
    instance.mp.Image = lambda **kwargs: kwargs["data"]
    instance.mp.ImageFormat = SimpleNamespace(SRGB=1)
    instance.extractor = Mock()
    yield instance
    instance.close()


def test_parallel_tasks_pair_exactly_one_frame(tracker):
    barrier = Barrier(2, timeout=3)
    rgb = np.zeros((48, 64, 3), dtype=np.uint8)

    def detect(image, ms):
        assert image is rgb and ms == 1234
        barrier.wait()
        return ms

    tracker.hands.detect_for_video = tracker.pose.detect_for_video = detect
    tracker.process(rgb, 1.234, 12)
    tracker.extractor.extract.assert_called_once_with(1234, 1234, 64, 48, 1.234, 12)
    assert tracker.timings["pose_timestamp_ms"] == tracker.timings["hand_timestamp_ms"] == 1234
    assert tracker.process(rgb, 1.2341, 13) is None
    assert tracker.process(rgb, 1.1, 14) is None
    assert tracker.extractor.extract.call_count == 1


@pytest.mark.parametrize("failure", ["hands", "pose"])
def test_no_partial_results_and_worker_joined_before_native_close(tracker, failure):
    started = Event()
    release = Event()
    finished = Event()
    closed = []

    def detect_pose(*args):
        started.set()
        try:
            assert release.wait(3)
            if failure == "pose":
                raise RuntimeError(failure)
        finally:
            finished.set()

    def detect_hand(*args):
        assert started.wait(3)
        if failure == "hands":
            raise RuntimeError(failure)
        release.set()

    tracker.pose.detect_for_video = detect_pose
    tracker.hands.detect_for_video = detect_hand
    tracker.pose.close = lambda: closed.append(finished.is_set())
    with pytest.raises(RuntimeError, match=failure):
        tracker.process(np.zeros((48, 64, 3)), 1.0, 0)
    release.set()
    tracker.close()
    tracker.close()
    assert closed == [True] and not tracker.close_errors
    tracker.extractor.extract.assert_not_called()


def test_no_landmark_copy_without_recording(monkeypatch):
    convert = Mock(side_effect=AssertionError("unexpected landmark copy"))
    monkeypatch.setattr(diagnostics, "asdict", convert)
    diagnostics.Recorder().tracking(None, {})
    convert.assert_not_called()
