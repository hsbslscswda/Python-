"""Trace synthetic water input stalls and event age. Never opens a camera."""

import argparse
import json
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication

from mirror_moon.app import STYLE, Window
from mirror_moon.pipeline import Pipeline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 10 <= args.seconds <= 86400:
        parser.error("duration must be between 10 and 86400 seconds")
    args.output.mkdir(parents=True, exist_ok=False)
    metric = args.output / "metrics.json"
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    QSurfaceFormat.setDefaultFormat(fmt)
    app = QApplication([])
    app.setStyleSheet(STYLE)
    options = SimpleNamespace(
        demo=True,
        mode="water",
        compat=False,
        autostart=True,
        camera=0,
        video=None,
        screenshot=None,
        screenshot_after=None,
        smoke_hidden=True,
        metrics=str(metric),
        quit_after=args.seconds,
        diagnostics=False,
        record_features=None,
    )
    produced, consumed = {}, set()
    gaps = []
    first = previous = None
    original = Pipeline._business

    def trace(pipeline, features, rgb=None):
        nonlocal first, previous
        t = features.timestamp
        if first is None:
            first = t
            emit = pipeline.events.publish

            def publish(event):
                emit(event)
                produced[event.event_id] = (event.kind, round(event.timestamp - first, 4))

            pipeline.events.publish = publish
        if previous is not None and t - previous > 0.15:
            gaps.append([round(previous - first, 4), round(t - first, 4)])
        previous = t
        return original(pipeline, features, rgb)

    window = Window(options)
    accept = window.data.events

    def consume(events):
        consumed.update(e.event_id for e in events)
        accept(events)

    window.data.events = consume
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    started = time.perf_counter()
    Pipeline._business = trace
    try:
        window.show()
        result = app.exec()
    finally:
        Pipeline._business = original
    stats = json.loads(metric.read_text("utf-8"))
    missing = [value for key, value in produced.items() if key not in consumed]
    report = {
        "synthetic_only": True,
        "elapsed": round(time.perf_counter() - started, 3),
        "input_gaps_over_150ms": gaps,
        "unconsumed_including_shutdown": missing,
        "events_by_id": produced,
        "metrics": stats,
    }
    (args.output / "trace.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    counts = Counter(kind for kind, _ in produced.values())
    print(dict(counts), len(gaps), "gaps", missing, "unconsumed", flush=True)
    assert not result and stats["workers_closed_cleanly"] and not stats["pipeline_error"]
    assert stats["renderer"].startswith("OpenGL") and not stats["events_expired"]
    assert all(counts[k] for k in ("water_open", "water_launch", "water_hit", "water_close"))


if __name__ == "__main__":
    main()
