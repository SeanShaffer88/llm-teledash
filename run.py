#!/usr/bin/env python3
"""llm-teledash entry point.

Samples local inference endpoints in the background and serves a live
telemetry dashboard. With no --config, runs against simulated endpoints.
"""
from __future__ import annotations

import argparse
import json
import threading
import time

from teledash.collector import MetricsStore, OllamaSampler, SimulatedSampler
from teledash.server import TelemetryServer


def load_samplers(args: argparse.Namespace):
    if args.config:
        with open(args.config, "r", encoding="utf-8") as fh:
            cfg = json.load(fh)
        return [OllamaSampler(**ep) for ep in cfg["endpoints"]]
    return [SimulatedSampler(name=f"sim-{i + 1}") for i in range(args.simulate)]


def main() -> None:
    parser = argparse.ArgumentParser(description="Local LLM telemetry dashboard")
    parser.add_argument("--host", default="127.0.0.1", help="bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8080, help="bind port (default 8080)")
    parser.add_argument("--config", help="JSON config with an 'endpoints' list for Ollama-compatible servers")
    parser.add_argument("--simulate", type=int, default=3, help="number of simulated endpoints when no config is given")
    parser.add_argument("--interval", type=float, default=2.0, help="sampling interval in seconds (default 2.0)")
    args = parser.parse_args()

    samplers = load_samplers(args)
    store = MetricsStore()

    def loop() -> None:
        while True:
            for sampler in samplers:
                store.add(sampler.name, sampler.probe())
            time.sleep(args.interval)

    threading.Thread(target=loop, daemon=True).start()

    server = TelemetryServer(store, host=args.host, port=args.port)
    print(f"llm-teledash dashboard: http://{server.address}")
    print(f"sampling {len(samplers)} endpoint(s) every {args.interval}s")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
