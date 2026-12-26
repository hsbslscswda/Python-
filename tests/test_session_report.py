import json
from pathlib import Path

import pytest


@pytest.fixture
def summarize(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "tools"))
    from session_report import summarize

    return summarize


def sample(seq, t, paired=True):
    return {
        "type": "tracking",
        "features": {
            "frame_id": seq,
            "timestamp": t,
            "valid": False,
            "arms": [{"hand_valid": True, "shape_age": 0.02, "landmarks": [[123.456, 234.567]]}],
        },
        "spell": {"mode": "water", "center": [123.456, 234.567]},
        "source": "private-camera-path",
        "timings": {
            "hand_timestamp_ms": 1,
            "pose_timestamp_ms": 1 if paired else 2,
            "pair_ms": 32.0,
            "hand_ms": 20.0,
            "pose_ms": 30.0,
        },
    }


def test_report_preserves_timing_boundaries_without_coordinates(summarize):
    items = [
        {"type": "header", "app_version": "fixture"},
        sample(0, 1),
        sample(3, 1.10, False),
        sample(4, 1.50),
        {"type": "event", "kind": "water_open"},
        {"type": "render", "data_age_ms": 77},
        sample(0, 100),
        sample(1, 100.05),
    ]
    report = summarize(map(json.dumps, items))
    assert report["events"] == {"water_open": 1}
    assert report["timestamp_mismatches"] == 1 and report["paired_timestamps"] == 5
    assert report["capture_to_paint_ms"]["median"] == 77
    assert report["pair_ms"]["p95"] == 32
    first, second = report["sessions"]
    assert first["sample_hz"] == 4 and first["gaps_over_limit"] == 1
    assert second["sample_hz"] == 20 and second["gaps_over_limit"] == 0
    assert first["fresh_hand_frames"] == 3 and not first["valid_pose_frames"]
    assert not any(key in json.dumps(report) for key in ("landmarks", "123.456", "private-camera-path"))


def test_report_does_not_invent_data_for_short_or_legacy_logs(summarize):
    row = sample(0, 1)
    del row["timings"]
    report = summarize([json.dumps(row)])
    assert report["pair_ms"] is None and report["paired_timestamps"] == 0
    assert report["sessions"][0]["sample_hz"] is None
    assert report["capture_to_paint_ms"] is None
    assert not summarize([])["sessions"]
