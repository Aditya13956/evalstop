# evalstop

[![ci](https://github.com/Aditya13956/evalstop/actions/workflows/ci.yml/badge.svg)](https://github.com/Aditya13956/evalstop/actions/workflows/ci.yml) [![MIT license](https://img.shields.io/badge/license-MIT-e0115f)](LICENSE) [![Try it live](https://img.shields.io/badge/try%20it-live-0b1f4b)](https://aditya13956.github.io/evalstop/)

**Stop paying for AI evals once the answer is clear.**

You changed a prompt, a model or an agent. Is it better? `evalstop` runs the old and new versions side by side and stops as soon as the evidence is strong enough.

On real results from 135 coding agents, it needed **67% fewer tasks** and gave **0 wrong verdicts in 2,000 comparisons**.

[![A simulated run: the range of likely differences narrows until evalstop stops at 126 of 500 examples](docs/preview.png)](https://aditya13956.github.io/evalstop/)

```bash
pip install git+https://github.com/Aditya13956/evalstop
evalstop demo
```

```text
Verdict        BETTER: B is better than A.
A              69.9%
B              83.6%
B minus A      +13.7 points (95% interval +0.7 to +28.3)
Examples used  73 of 1000 (93% not needed)
Holds for      future examples
```

No API key. No dependencies. Python 3.11+.

**[Try it in your browser](https://aditya13956.github.io/evalstop/)**. Paste two lists of pass/fail results or scores, even straight from a spreadsheet; nothing is uploaded. New to this? Read [Is the new prompt really better?](https://aditya13956.github.io/evalstop/is-the-new-prompt-better.html)

## The problem

Teams usually do one of two things:

1. **Run every example, every time.** Safe, but slow and expensive for agents.
2. **Watch the score and stop when it looks good.** Cheap, but wrong. With two *equally good* systems, checking a p-value after every example announced a false winner in **29.5%** of our runs. `evalstop` did so in **1.5%**.

## Use it

**In Python**

```python
from evalstop import compare

result = compare(examples, score_old, score_new, margin=0.05)  # each scorer returns 0 to 1
print(result.verdict, result.used)
```

**On evals you already ran** (each line: `{"id": "case-1", "score": 1}`)

```bash
evalstop replay old.jsonl new.jsonl
```

**With any language.** Each command reads one example as JSON and prints a score.

```bash
evalstop run --data cases.jsonl --a "python old.py" --b "python new.py" --workers 8
```

**In GitHub Actions**, to block a pull request that makes your AI worse:

```yaml
- uses: Aditya13956/evalstop@v0.2.1
  with:
    data: evals/cases.jsonl
    a: python evals/current.py
    b: python evals/candidate.py
```

**In a coding agent:** copy `skills/evalstop` into your agent's skills folder.

## Verdicts

| Verdict | Meaning | Exit code |
|---|---|---|
| `BETTER` | B beats A | 0 |
| `SAME` | The difference is smaller than your margin | 0 |
| `SAFE` | B is not worse than A by more than your margin (`--goal no-regression`) | 0 |
| `WORSE` | B loses to A. With `--goal no-regression`: by more than your margin | 1 |
| `NO_GAIN` | B does not beat A by your margin (`--goal improve`) | 1 |
| `UNDECIDED` | Not enough evidence | 3, or 0 with `--undecided pass` |

Errors exit with 2.

**`SAME` or `BETTER` can both be right.** If B is truly ahead by less than your margin, it is better *and* within the margin. evalstop reports whichever it proves first, so another `--seed` may say the other. Use `--goal no-regression` to ask "is it safe to ship?", or a smaller margin to look for small gains.

**Have enough examples.** Even two identical versions need 131 examples to be cleared with a 5-point margin, or 64 with a 10-point margin. With fewer, expect `UNDECIDED`, which fails a build unless you pass `--undecided pass`.

## Results on real agents

We took the public per-task results of 135 agents on SWE-bench Verified (500 tasks), picked 2,000 random pairs, and checked each verdict against the known difference. Margin 5 points, 95% confidence.

| True gap between agents | Pairs | Tasks skipped | Reached a verdict | Wrong |
|---|---|---|---|---|
| 0 to 2 points | 121 | 4% | 12% | 0 |
| 2 to 5 points | 177 | 6% | 16% | 0 |
| 5 to 10 points | 263 | 34% | 68% | 0 |
| 10 to 20 points | 518 | 76% | 99% | 0 |
| Over 20 points | 921 | 93% | 100% | 0 |
| **All** | **2,000** | **67%** | **83%** | **0** |

**Read this table honestly:** big differences are settled quickly. Small ones are not, and no method can settle them cheaply. `evalstop` says `UNDECIDED` instead of guessing.

This replays published pass/fail results. It does not rerun the agents, and it counts tasks, not dollars.

If you only need to know what *this exact dataset* would say, add `--whole-dataset`. It skipped 76% of tasks, always reached a verdict, and was wrong in 1 of 2,000 pairs.

Reproduce everything: [`benchmarks/benchmark.py`](benchmarks/benchmark.py), output in [`results.json`](benchmarks/results.json).

## A real example

Is plain BM25 search as good as hybrid search in [this RAG project](https://github.com/Aditya13956/rag-doc-assistant)? We scored whether the right passage was in the top 5 for SQuAD v2 questions.

| | Questions | Time | Answer |
|---|---|---|---|
| Run everything | 5,928 | 33 s | BM25 ahead by 1.75 points |
| evalstop, 5-point margin | 508 | 4 s | `SAME`: no gap over 5 points |

Across 200 shuffles it said `SAME` 157 times and `BETTER` 43 times, for the reason above. Run it yourself with [`examples/rag_search.py`](examples/rag_search.py). Many of these questions share a passage, so they are not fully independent.

## Can you trust the 95%?

We tried to break it. `benchmarks/stress.py` runs 2,000 trials on each of nine cases placed where mistakes are most likely, such as equal versions, or a loss of exactly the margin. The promise is at most 5% wrong. The worst case was 1.55%. Output: [`stress.json`](benchmarks/stress.json).

## How it works

Think of a bet against the claim "B is no better than A". If the claim is true, no strategy can be expected to profit, so the chance of *ever* multiplying your money by 40 is at most 1 in 40 (Ville's inequality). When that happens, the claim is rejected. Because the limit covers the whole run, you can look after every example. We place that bet in both directions, which gives 95% confidence.

The code is short: [`core.py`](src/evalstop/core.py).

## Limits

- Scores must be between 0 and 1, and both versions must run on the same examples.
- Examples should be independent. Ten rewrites of one question are not ten examples.
- The observed difference tends to look too big when a run stops early. In a simulation with a true gap of 10 points, winners showed 13.4 on average. Quote the interval, not the single number.
- Do not rerun with new seeds until you like the verdict. That breaks the 95% promise.
- `Gate` expects examples in random order. `compare` and the commands shuffle for you.
- A and B run at the same time, so they must not change shared state.
- It trusts your scorer. A biased LLM judge gives a confident wrong answer.
- Comparing many versions against one baseline needs a smaller `--alpha` (divide it by the number of versions).
- With `--workers N`, a batch that has started is finished and counted.

## Related work

The statistics are not new, and stopping evals early has been studied before. `evalstop` is a small release gate built on these ideas:

- Waudby-Smith and Ramdas, *Estimating means of bounded random variables by betting*
- [Stop Guessing When to Stop Testing](https://arxiv.org/abs/2607.08522): group sequential testing for model evaluation
- [optstop](https://github.com/UKGovernmentBEIS/optstop): Bayesian, precision-based stopping for Inspect

Benchmark data: [SWE-bench/experiments](https://github.com/SWE-bench/experiments) (commit `40f164d`, downloaded, not redistributed).

## Contributing

Ideas, bug reports and pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md). Security notes are in [SECURITY.md](SECURITY.md).

Made by [Aditya Lal](https://github.com/Aditya13956) ([LinkedIn](https://linkedin.com/in/aditya-lal-444b57258)). MIT licensed.
