# Roadmap

## Available now

The dashboard reports token rate, response time, and context use from configured Ollama-compatible endpoints. Without a configuration it runs in simulation mode. It uses Python's standard library.

## Next priorities

- Label simulated data, stale measurements, and endpoints that are down. Keep the last good reading with its age rather than showing a misleading zero.
- Check that a slow endpoint does not prevent the dashboard from updating other endpoints. Show the time and test request used for each reading.
- Explain that measuring a real endpoint sends a small generation request. Test timeouts and different sampling intervals against a local test server.

See the [usage guide](README.md) and [example configuration](config.example.json).
