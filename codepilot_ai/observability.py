"""Minimal in-process metrics (Prometheus text format) and structured logging."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import defaultdict
from typing import Any


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._started = time.time()

    def inc(self, name: str, amount: float = 1.0, **labels: str) -> None:
        key = (name, tuple(sorted((str(k), str(v)) for k, v in labels.items())))
        with self._lock:
            self._counters[key] += amount

    def render(self) -> str:
        lines = [
            "# HELP codepilot_uptime_seconds Process uptime in seconds.",
            "# TYPE codepilot_uptime_seconds gauge",
            f"codepilot_uptime_seconds {time.time() - self._started:.3f}",
        ]
        with self._lock:
            items = sorted(self._counters.items())
        seen_names: set[str] = set()
        for (name, labels), value in items:
            if name not in seen_names:
                lines.append(f"# TYPE {name} counter")
                seen_names.add(name)
            label_text = ""
            if labels:
                rendered = ",".join(f'{k}="{v}"' for k, v in labels)
                label_text = "{" + rendered + "}"
            lines.append(f"{name}{label_text} {value:g}")
        return "\n".join(lines) + "\n"


metrics = Metrics()


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in ("request_id", "method", "path", "status_code", "duration_ms"):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
