# llm-teledash

Tracks token throughput, context utilization, and response latency in real time across local inference endpoints.

**On this page:** [Start here](#start-here) · [Guide](#help-and-reference)

## Start here

Pure Python standard library — no dependencies to install.

## Quick start

```bash
python3 run.py                 # simulated endpoints, dashboard on http://127.0.0.1:8080
```

## Help and reference

<details>
<summary>Usage and troubleshooting</summary>

## Monitoring real local endpoints

Point it at Ollama-compatible servers via a JSON config (see `config.example.json`):

```bash
python3 run.py --config config.example.json --port 8080
```

Each endpoint is probed with a tiny generation request; token throughput comes from `eval_count`/`eval_duration`, latency from `total_duration`, and context utilization from the active context window versus the model's context length.

## Options

| Flag | Default | Description |
| --- | --- | --- |
| `--host` | `127.0.0.1` | Bind host |
| `--port` | `8080` | Bind port |
| `--config` | none | JSON file with an `endpoints` list (Ollama-compatible) |
| `--simulate` | `3` | Number of simulated endpoints when no config is given |
| `--interval` | `2.0` | Sampling interval in seconds |

## HTTP API

- `GET /api/metrics?window=60` — per-endpoint summaries (current + windowed averages, p95 latency, context utilization)
- `GET /api/series?name=<endpoint>&window=300` — raw time series for an endpoint

</details>

<details>
<summary>Build, tests and automation</summary>

## Tests

```bash
python3 -m unittest discover -s tests -v
```

</details>
