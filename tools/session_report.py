"""Aggregate opt-in diagnostics locally. Never export coordinates or source paths."""

import argparse
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np

from mirror_moon.config import DEFAULTS


def distribution(samples):
    if not samples:
        return None
    median, p95 = np.percentile(samples, (50, 95))
    return {"n": len(samples), "median": round(float(median), 2), "p95": round(float(p95), 2)}


def summarize(stream):
    """Measure recorded samples, not intent, exposure, display refresh or gesture accuracy."""
    version = None
    sessions = []
    previous = None
    events = Counter()
    ages = []
    timings = {name: [] for name in ("hand_ms", "pose_ms", "pair_ms")}
    pairs = mismatches = 0
    for line in stream:
        if not line.strip():
            continue
        row = json.loads(line)
        kind = row.get("type")
        if kind == "header":
            version = row.get("app_version")
        elif kind == "event":
            events[row["kind"]] += 1
        elif kind == "render":
            age = row.get("data_age_ms")
            if age is not None and math.isfinite(age):
                ages.append(age)
        elif kind == "tracking":
            features = row["features"]
            frame = features["frame_id"]
            timestamp = features["timestamp"]
            if previous is None or frame <= previous[0] or timestamp <= previous[1]:
                current = {
                    "frames": 0,
                    "valid_pose_frames": 0,
                    "fresh_hand_frames": 0,
                    "duration_s": 0.0,
                    "gaps_over_limit": 0,
                    "max_gap_ms": None,
                    "modes": Counter(),
                    "paused_frames": 0,
                }
                sessions.append(current)
            else:
                gap = timestamp - previous[1]
                current["duration_s"] += gap
                current["max_gap_ms"] = max(current["max_gap_ms"] or 0, gap * 1000)
                current["gaps_over_limit"] += gap > DEFAULTS.max_gap
            previous = frame, timestamp
            current["frames"] += 1
            current["modes"][(row.get("spell") or {}).get("mode", "unknown")] += 1
            current["paused_frames"] += bool((row.get("controls") or {}).get("paused"))
            current["valid_pose_frames"] += bool(features.get("valid"))
            current["fresh_hand_frames"] += any(
                a.get("hand_valid") and a.get("shape_age", 0.0) <= DEFAULTS.gesture_max_age
                for a in features.get("arms", [])
            )
            measured = row.get("timings") or {}
            for key, values in timings.items():
                value = measured.get(key)
                if value is not None and math.isfinite(value):
                    values.append(value)
            hand, pose = measured.get("hand_timestamp_ms"), measured.get("pose_timestamp_ms")
            if hand is not None and pose is not None:
                pairs += 1
                mismatches += hand != pose
    for session in sessions:
        duration = session["duration_s"]
        session["sample_hz"] = round((session["frames"] - 1) / duration, 2) if duration else None
        session["duration_s"] = round(duration, 3)
        if session["max_gap_ms"] is not None:
            session["max_gap_ms"] = round(session["max_gap_ms"], 2)
    return {
        "app_version": version,
        "sessions": sessions,
        "events": events,
        "paired_timestamps": pairs,
        "timestamp_mismatches": mismatches,
        "capture_to_paint_ms": distribution(ages),
        **{key: distribution(values) for key, values in timings.items()},
    }


def main():
    parser = argparse.ArgumentParser(description="本机诊断汇总，采样频率不代表动作成功率")
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with args.input.open(encoding="utf-8") as stream:
        report = json.dumps(summarize(stream), ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        with args.output.open("x", encoding="utf-8") as target:
            target.write(report + "\n")
    print(report)


if __name__ == "__main__":
    main()
