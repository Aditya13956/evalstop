"""Reproduce every number in the README.

    git clone --depth 1 https://github.com/SWE-bench/experiments
    python benchmarks/benchmark.py experiments

Uses the public per-task results of every agent on SWE-bench Verified (500 tasks).
"""
import json
import math
import random
import sys
from pathlib import Path
from statistics import mean, median

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from evalstop import Gate  # noqa: E402

TASKS = 500


def peeking_p_value(wins, losses):
    """Usual paired test (McNemar, normal approximation), checked after every example."""
    n = wins + losses
    return 1.0 if n < 10 else math.erfc(abs(wins - losses) / math.sqrt(2 * n))


def false_alarms(runs=2000):
    """A and B are equally good. How often does each method announce a winner?"""
    rng, naive, ours = random.Random(0), 0, 0
    for _ in range(runs):
        gate, wins, losses, fooled = Gate(margin=0.05), 0, 0, False
        for _ in range(TASKS):
            u = rng.random()
            a, b = (0, 1) if u < 0.1 else (1, 0) if u < 0.2 else (1, 1)
            wins, losses = wins + (b > a), losses + (a > b)
            fooled = fooled or peeking_p_value(wins, losses) < 0.05
            if not gate.decided:
                gate.add(a, b)
        naive += fooled
        ours += gate.verdict in ("BETTER", "WORSE")
    return {"runs": runs, "peeking_p_value": naive / runs, "evalstop": ours / runs}


def load(root):
    agents = {}
    for path in sorted(Path(root).glob("evaluation/verified/*/results/results.json")):
        agents[path.parts[-3]] = set(json.loads(path.read_text())["resolved"])
    ids = sorted(set().union(*agents.values()))
    # Tasks that no agent ever solved are missing from the files: both sides score 0 there.
    ids += [f"never-solved-{i}" for i in range(TASKS - len(ids))]
    return agents, ids


def correct(verdict, truth, margin=0.05):
    return {"BETTER": truth > 0, "WORSE": truth < 0, "SAME": abs(truth) < margin}.get(verdict)


def play(a, b, ids, rng, replace, size=None):
    order = rng.choices(ids, k=TASKS) if replace else rng.sample(ids, TASKS)
    gate = Gate(margin=0.05, size=size)
    for n, i in enumerate(order, 1):
        gate.add(i in a, i in b)
        if gate.decided:
            break
    return gate.verdict, n


def real_agents(root, pairs=2000):
    agents, ids = load(root)
    names, out = sorted(agents), {"agents": len(agents), "pairs": pairs}
    for mode in ("future examples", "whole dataset"):
        rng, rows = random.Random(1), []
        for _ in range(pairs):
            x, y = rng.sample(names, 2)
            truth = (len(agents[y]) - len(agents[x])) / TASKS
            # "future examples": draw with replacement, so the 500 tasks ARE the population
            # and the true difference is known exactly.
            future = mode == "future examples"
            verdict, used = play(agents[x], agents[y], ids, rng, future, None if future else TASKS)
            rows.append((abs(truth), verdict, used, correct(verdict, truth)))
        table = []
        for low, high in ((0, .02), (.02, .05), (.05, .10), (.10, .20), (.20, 1)):
            part = [r for r in rows if low <= r[0] < high]
            table.append({"true_gap": f"{low:.0%} to {high:.0%}", "pairs": len(part),
                          "decided": round(mean(r[1] != "UNDECIDED" for r in part), 3),
                          "median_used": median(r[2] for r in part),
                          "mean_saved": round(1 - mean(r[2] for r in part) / TASKS, 3),
                          "wrong": sum(r[3] is False for r in part)})
        out[mode] = {"decided": round(mean(r[1] != "UNDECIDED" for r in rows), 4),
                     "wrong_verdicts": sum(r[3] is False for r in rows),
                     "mean_saved": round(1 - mean(r[2] for r in rows) / TASKS, 4), "by_gap": table}
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    results = {"equal_systems": false_alarms(), "swe_bench_verified": real_agents(sys.argv[1])}
    text = json.dumps(results, indent=2)
    Path(__file__).with_name("results.json").write_text(text + "\n")
    print(text)
