"""Try to break the 95% promise. Every case sits exactly on the line where mistakes are most likely.

    python benchmarks/stress.py
"""
import json
import random
import sys
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from evalstop import Gate  # noqa: E402

RUNS, LENGTH = 2000, 400


def binary(up, down):
    def draw(rng):
        u = rng.random()
        return (0, 1) if u < up else (1, 0) if u < up + down else (1, 1)
    return draw


def graded(shift):
    """Scores between 0 and 1, true difference = shift."""
    return lambda rng: (0.1 + 0.6 * rng.random(), 0.1 + shift + 0.6 * rng.random())


# name: (draw, goal, verdicts that would be wrong)
CASES = {
    "equal, rare differences": (binary(.02, .02), "compare", ("BETTER", "WORSE")),
    "equal, frequent differences": (binary(.25, .25), "compare", ("BETTER", "WORSE")),
    "equal, graded scores": (graded(0), "compare", ("BETTER", "WORSE")),
    "exactly 5 points better": (binary(.10, .05), "compare", ("SAME", "WORSE")),
    "exactly 5 points worse": (binary(.05, .10), "compare", ("SAME", "BETTER")),
    "exactly 5 points worse, no-regression": (binary(.05, .10), "no-regression", ("SAFE", "BETTER", "WORSE")),
    "5 points worse, graded, no-regression": (graded(-.05), "no-regression", ("SAFE", "BETTER", "WORSE")),
    "exactly 5 points better, improve": (binary(.10, .05), "improve", ("NO_GAIN", "WORSE")),
}


def play(name):
    draw, goal, bad = CASES[name]
    rng, wrong = random.Random(name), 0
    for _ in range(RUNS):
        gate = Gate(0.05, 0.05, goal)
        for _ in range(LENGTH):
            if gate.add(*draw(rng)) != "UNDECIDED":
                break
        wrong += gate.verdict in bad
    return name, wrong / RUNS


def whole_dataset(_):
    """Fixed datasets of 200: is the verdict the same as after scoring everything?"""
    rng, wrong = random.Random(9), 0
    for _ in range(RUNS):
        net = rng.choice([0, 1, -1, 10, -10])  # ties, one-example gaps, and exactly the margin
        rows = [(0, 1)] * (20 + max(net, 0)) + [(1, 0)] * (20 + max(-net, 0))
        rows += [(1, 1)] * (200 - len(rows))
        rng.shuffle(rows)
        gate = Gate(0.05, 0.05, size=200)
        for a, b in rows:
            if gate.add(a, b) != "UNDECIDED":
                break
        wrong += {"BETTER": net <= 0, "WORSE": net >= 0, "SAME": abs(net) >= 10}.get(gate.verdict, False)
    return "whole dataset, hardest cases", wrong / RUNS


if __name__ == "__main__":
    with Pool() as pool:
        jobs = [pool.apply_async(play, (n,)) for n in CASES] + [pool.apply_async(whole_dataset, (0,))]
        rates = dict(job.get() for job in jobs)
    Path(__file__).with_name("stress.json").write_text(json.dumps({"runs_per_case": RUNS, "limit": 0.05, "wrong": rates}, indent=2) + "\n")
    for name, rate in rates.items():
        print(f"{rate:6.2%}  {name}")
    sys.exit(max(rates.values()) > 0.05)
