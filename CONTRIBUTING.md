# Contributing

`pip install -e ".[dev]" && pytest -q`

- Keep the core free of dependencies and easy to read.
- Any change to `core.py` must keep the false-winner test passing. Rerun `benchmarks/benchmark.py` and commit the new `results.json`.
- Good first issues: importers for promptfoo, DeepEval and Inspect result files.
