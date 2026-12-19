# Changelog

## 0.2.1

**Fixed**
- `--retries` hid how often a command failed. The number of retried failures is now reported for A and B.
- An unexpected error could print a message with no meaning, such as `'id'`. It now names the error type.

## 0.2.0

A full audit. Please upgrade: 0.1.0 could give a wrong exit code or miss a broken file.

**Behaviour change**
- `--goal no-regression` now fails only when B is worse by *more than your margin*. Before, it could block a loss you had said was acceptable.

**Fixed**
- Crashes on an empty command, a huge number or deeply nested JSON exited with 1, which means "B is worse". Every error now exits with 2.
- `replay` checks every score first. Before, stopping early could hide an invalid score.
- Files saved with a Windows BOM, or with a Unicode line separator inside text, were rejected.
- A timeout left processes started by your command running.
- Error messages printed your full command, which could include an API key.
- Async scorers, missing scores and a fractional dataset size gave confusing errors or none.

**Added**
- `UNDECIDED` now says how many examples your margin needs. `--undecided pass` stops it from failing a build.
- `--retries` for commands that fail now and then.
- A warning when results contradict each other, usually because `Gate` was fed sorted data.
- `benchmarks/stress.py`, which tests the error rate on the hardest cases.

## 0.1.0

First release.
