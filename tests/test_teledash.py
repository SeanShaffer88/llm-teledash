import json
import os
import sys
import time
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from teledash.collector import MetricsStore, Sample, SimulatedSampler, _percentile
from teledash.server import TelemetryServer


class SampleTests(unittest.TestCase):
    def test_context_utilization(self):
        s = Sample(time.time(), 10.0, 50.0, 2048, 8192)
        self.assertAlmostEqual(s.context_utilization, 0.25)

    def test_context_utilization_clamped_and_zero_size(self):
        self.assertEqual(Sample(time.time(), 0, 0, 9999, 8192).context_utilization, 1.0)
        self.assertEqual(Sample(time.time(), 0, 0, 10, 0).context_utilization, 0.0)

    def test_percentile(self):
        self.assertEqual(_percentile([], 95), 0.0)
        self.assertEqual(_percentile([5.0], 95), 5.0)
        self.assertEqual(_percentile([1.0, 2.0, 3.0, 4.0], 50), 2.5)


class MetricsStoreTests(unittest.TestCase):
    def test_summary_aggregation(self):
        store = MetricsStore()
        now = time.time()
        store.add("a", Sample(now - 2, 10.0, 100.0, 100, 1000))
        store.add("a", Sample(now - 1, 20.0, 200.0, 200, 1000))
        store.add("a", Sample(now, 30.0, 300.0, 300, 1000))
        s = store.summary("a", window_seconds=60)
        self.assertEqual(s["endpoint"], "a")
        self.assertTrue(s["online"])
        self.assertAlmostEqual(s["tokens_per_sec"], 30.0)
        self.assertAlmostEqual(s["tokens_per_sec_avg"], 20.0)
        self.assertAlmostEqual(s["latency_ms_avg"], 200.0)
        self.assertAlmostEqual(s["latency_ms_p95"], 290.0)
        self.assertAlmostEqual(s["context_utilization"], 0.3)
        self.assertEqual(s["samples"], 3)

    def test_window_filtering_and_offline(self):
        store = MetricsStore()
        store.add("a", Sample(time.time() - 3600, 99.0, 1.0, 1, 1))
        store.add("a", Sample(time.time(), 5.0, 50.0, 10, 100, ok=False, error="boom"))
        s = store.summary("a", window_seconds=60)
        self.assertFalse(s["online"])
        self.assertEqual(s["error"], "boom")
        self.assertEqual(s["samples"], 1)
        self.assertEqual(store.endpoints(), ["a"])

    def test_series_shape(self):
        store = MetricsStore()
        store.add("a", Sample(time.time(), 12.0, 80.0, 512, 1024))
        pts = store.series("a", 60)
        self.assertEqual(len(pts), 1)
        self.assertAlmostEqual(pts[0]["context_utilization"], 0.5)
        self.assertIn("tokens_per_sec", pts[0])


class SimulatedSamplerTests(unittest.TestCase):
    def test_samples_in_range(self):
        sim = SimulatedSampler(name="sim", context_size=8192, seed=42)
        for _ in range(50):
            s = sim.probe()
            self.assertTrue(5.0 <= s.tokens_per_sec <= 150.0)
            self.assertTrue(0.0 <= s.context_used <= 8192)
            self.assertTrue(s.ok)


class ServerTests(unittest.TestCase):
    def test_api_endpoints(self):
        store = MetricsStore()
        store.add("sim-1", Sample(time.time(), 42.0, 88.0, 4096, 8192))
        server = TelemetryServer(store, host="127.0.0.1", port=0)
        server.start_background()
        try:
            base = f"http://127.0.0.1:{server.httpd.server_address[1]}"
            with urllib.request.urlopen(base + "/api/metrics?window=60", timeout=5) as resp:
                data = json.loads(resp.read().decode())
            self.assertIn("endpoints", data)
            self.assertIn("sim-1", data["endpoints"])
            self.assertAlmostEqual(data["endpoints"]["sim-1"]["tokens_per_sec"], 42.0)

            with urllib.request.urlopen(base + "/api/series?name=sim-1&window=60", timeout=5) as resp:
                series = json.loads(resp.read().decode())
            self.assertEqual(len(series["points"]), 1)

            with urllib.request.urlopen(base + "/", timeout=5) as resp:
                html = resp.read().decode()
            self.assertIn("llm-teledash", html)
        finally:
            server.shutdown()


if __name__ == "__main__":
    unittest.main()
