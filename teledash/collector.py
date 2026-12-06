"""Endpoint sampling and in-memory metrics aggregation."""
from __future__ import annotations

import json
import math
import random
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass
class Sample:
    timestamp: float
    tokens_per_sec: float
    latency_ms: float
    context_used: int
    context_size: int
    ok: bool = True
    error: str = ""

    @property
    def context_utilization(self) -> float:
        if self.context_size <= 0:
            return 0.0
        return max(0.0, min(1.0, self.context_used / self.context_size))


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = int(math.floor(rank))
    high = int(math.ceil(rank))
    if low == high:
        return ordered[low]
    frac = rank - low
    return ordered[low] + (ordered[high] - ordered[low]) * frac


class MetricsStore:
    """Thread-safe ring buffer of samples, keyed by endpoint name."""

    def __init__(self, capacity: int = 600):
        self._capacity = capacity
        self._lock = threading.Lock()
        self._samples: Dict[str, deque] = {}

    def add(self, endpoint: str, sample: Sample) -> None:
        with self._lock:
            buf = self._samples.setdefault(endpoint, deque(maxlen=self._capacity))
            buf.append(sample)

    def endpoints(self) -> List[str]:
        with self._lock:
            return sorted(self._samples)

    def history(self, endpoint: str, window_seconds: Optional[float] = None) -> List[Sample]:
        now = time.time()
        with self._lock:
            buf = list(self._samples.get(endpoint, ()))
        if window_seconds is not None:
            cutoff = now - window_seconds
            buf = [s for s in buf if s.timestamp >= cutoff]
        return buf

    def latest(self, endpoint: str) -> Optional[Sample]:
        with self._lock:
            buf = self._samples.get(endpoint)
            return buf[-1] if buf else None

    def summary(self, endpoint: str, window_seconds: float = 60.0) -> dict:
        hist = self.history(endpoint, window_seconds)
        latest = hist[-1] if hist else None
        tps = [s.tokens_per_sec for s in hist if s.ok]
        lat = [s.latency_ms for s in hist if s.ok]
        return {
            "endpoint": endpoint,
            "online": bool(latest and latest.ok),
            "error": latest.error if latest else "no samples",
            "tokens_per_sec": latest.tokens_per_sec if latest else 0.0,
            "tokens_per_sec_avg": (sum(tps) / len(tps)) if tps else 0.0,
            "latency_ms": latest.latency_ms if latest else 0.0,
            "latency_ms_avg": (sum(lat) / len(lat)) if lat else 0.0,
            "latency_ms_p95": _percentile(lat, 95),
            "context_used": latest.context_used if latest else 0,
            "context_size": latest.context_size if latest else 0,
            "context_utilization": latest.context_utilization if latest else 0.0,
            "samples": len(hist),
        }

    def all_summaries(self, window_seconds: float = 60.0) -> dict:
        return {name: self.summary(name, window_seconds) for name in self.endpoints()}

    def series(self, endpoint: str, window_seconds: float) -> List[dict]:
        return [
            {
                "t": s.timestamp,
                "tokens_per_sec": s.tokens_per_sec,
                "latency_ms": s.latency_ms,
                "context_utilization": s.context_utilization,
                "ok": s.ok,
            }
            for s in self.history(endpoint, window_seconds)
        ]


class OllamaSampler:
    """Probes an Ollama-compatible local inference endpoint.

    Sends a tiny generation request and derives token throughput from the
    eval_count/eval_duration fields, latency from total_duration, and
    context utilization from the returned context window and the model's
    advertised context length.
    """

    def __init__(
        self,
        name: str,
        url: str,
        model: str,
        context_size: Optional[int] = None,
        timeout: float = 5.0,
        probe_prompt: str = "Say OK",
        probe_tokens: int = 4,
    ):
        self.name = name
        self.url = url.rstrip("/")
        self.model = model
        self.context_size = context_size
        self.timeout = timeout
        self.probe_prompt = probe_prompt
        self.probe_tokens = probe_tokens
        self._detected_context_size: Optional[int] = None

    def _post(self, path: str, payload: dict) -> dict:
        req = urllib.request.Request(
            self.url + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode())

    def _detect_context_size(self) -> int:
        if self._detected_context_size is not None:
            return self._detected_context_size
        try:
            info = self._post("/api/show", {"name": self.model})
            model_info = info.get("model_info") or {}
            for key, value in model_info.items():
                if key.endswith("context_length") and isinstance(value, int):
                    self._detected_context_size = value
                    return value
        except (urllib.error.URLError, OSError, ValueError):
            pass
        return 0

    def probe(self) -> Sample:
        started = time.perf_counter()
        try:
            context_size = self.context_size or self._detect_context_size()
            gen = self._post(
                "/api/generate",
                {
                    "model": self.model,
                    "prompt": self.probe_prompt,
                    "stream": False,
                    "options": {"num_predict": self.probe_tokens, "temperature": 0},
                },
            )
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            eval_count = float(gen.get("eval_count") or 0)
            eval_duration_ns = float(gen.get("eval_duration") or 0)
            tps = (eval_count / (eval_duration_ns / 1e9)) if eval_duration_ns > 0 else 0.0
            total_ms = float(gen.get("total_duration") or 0) / 1e6
            latency = total_ms if total_ms > 0 else elapsed_ms
            context_used = len(gen.get("context") or [])
            return Sample(time.time(), tps, latency, context_used, context_size)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return Sample(
                time.time(), 0.0, 0.0, 0, self.context_size or 0, ok=False, error=str(exc)[:200]
            )


class SimulatedSampler:
    """Generates plausible synthetic samples so the dashboard works with no
    live inference server attached."""

    def __init__(self, name: str, context_size: int = 8192, seed: Optional[int] = None):
        self.name = name
        self.context_size = context_size
        self._rng = random.Random(seed)
        self._tps = 40.0
        self._latency = 120.0
        self._context_used = int(context_size * 0.3)

    def probe(self) -> Sample:
        rng = self._rng
        self._tps = max(5.0, min(150.0, self._tps + rng.gauss(0, 4)))
        self._latency = max(20.0, min(900.0, 900.0 / self._tps * 8.0 + rng.gauss(0, 15)))
        self._context_used = max(
            0,
            min(self.context_size, self._context_used + int(rng.gauss(0, self.context_size * 0.01))),
        )
        return Sample(
            time.time(), round(self._tps, 2), round(self._latency, 1), self._context_used, self.context_size
        )
