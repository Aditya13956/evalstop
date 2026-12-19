"""Command line: evalstop demo | replay | run"""
from __future__ import annotations

import argparse
import json
import os
import random
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

from . import __version__
from .core import Result
from .runner import compare

EXIT = {"pass": 0, "fail": 1, "error": 2, "undecided": 3}

MEANING = {
    "BETTER": "B is better than A.",
    "WORSE": "B is worse than A.",
    "SAME": "B and A are the same, within your margin.",
    "SAFE": "B is not worse than A by more than your margin.",
    "NO_GAIN": "B does not beat A by more than your margin.",
    "UNDECIDED": "Not enough evidence. Add examples or accept a wider margin.",
}


def read_jsonl(path: str) -> List[dict]:
    rows = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                row = json.loads(line)
            except json.JSONDecodeError as err:
                raise ValueError(f"{path}:{number}: not valid JSON ({err.msg})") from None
            if not isinstance(row, dict):
                raise ValueError(f"{path}:{number}: expected a JSON object")
            rows.append(row)
    return rows


def read_scores(path: str, key: str) -> Dict[str, float]:
    scores: Dict[str, float] = {}
    for row in read_jsonl(path):
        if "id" not in row or key not in row:
            raise ValueError(f'{path}: every line needs "id" and "{key}"')
        if not isinstance(row[key], (bool, int, float)):
            raise ValueError(f'{path}: "{key}" for id {row["id"]} must be a number or true/false')
        if str(row["id"]) in scores:
            raise ValueError(f'{path}: duplicate id {row["id"]}')
        scores[str(row["id"])] = float(row[key])
    return scores


def command_scorer(command: str, timeout: float):
    argv = command if os.name == "nt" else shlex.split(command)  # Windows parses it itself

    def score(example: dict) -> float:
        done = subprocess.run(argv, input=json.dumps(example), capture_output=True, text=True, timeout=timeout)
        if done.returncode:
            raise ValueError(f"`{command}` failed with code {done.returncode}: {done.stderr.strip()[-300:]}")
        try:
            return float(done.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError):
            raise ValueError(f"`{command}` must print a score from 0 to 1 on its last line") from None

    return score


def report(result: Result, total: int, fmt: str) -> str:
    if fmt == "json":
        return json.dumps({**result.to_dict(), "available": total}, indent=2)
    saved = 1 - result.used / total
    rows = [
        ("Verdict", f"{result.verdict}: {MEANING[result.verdict]}"),
        ("A", f"{result.mean_a:.1%}"),
        ("B", f"{result.mean_b:.1%}"),
        ("B minus A", f"{100 * result.difference:+.1f} points "
                      f"({result.confidence:.0%} interval {100 * result.low:+.1f} to {100 * result.high:+.1f})"),
        ("Examples used", f"{result.used} of {total} ({saved:.0%} not needed)"),
        ("Holds for", result.target),
    ]
    if fmt == "markdown":
        return "\n".join(["| evalstop | |", "|---|---|"] + [f"| {k} | {v} |" for k, v in rows])
    return "\n".join(f"{k:<14} {v}" for k, v in rows)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="evalstop", description="Stop paying for AI evals once the answer is clear.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--margin", type=float, default=0.05, help="smallest difference you care about (default 0.05)")
    shared.add_argument("--alpha", type=float, default=0.05, help="error rate over the whole run (default 0.05)")
    shared.add_argument("--goal", choices=["compare", "improve", "no-regression"], default="compare")
    shared.add_argument("--whole-dataset", action="store_true",
                        help="only predict what this exact dataset would say; needs fewer examples")
    shared.add_argument("--seed", type=int, default=0, help="shuffle seed")
    shared.add_argument("--format", choices=["text", "json", "markdown"], default="text")

    sub.add_parser("demo", parents=[shared], help="simulated example, no API key needed")
    replay = sub.add_parser("replay", parents=[shared], help="see when finished evals could have stopped")
    replay.add_argument("a", help="JSONL with id and score for the current version")
    replay.add_argument("b", help="JSONL with id and score for the new version")
    replay.add_argument("--key", default="score", help="score field (default: score)")
    run = sub.add_parser("run", parents=[shared], help="run two commands and stop early")
    run.add_argument("--data", required=True, help="JSONL, one example per line")
    run.add_argument("--a", required=True, help="command: example JSON on stdin, score 0 to 1 on stdout")
    run.add_argument("--b", required=True)
    run.add_argument("--workers", type=int, default=1, help="examples scored at the same time")
    run.add_argument("--timeout", type=float, default=600, help="seconds per command")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    options = dict(margin=args.margin, alpha=args.alpha, goal=args.goal,
                   whole_dataset=args.whole_dataset, seed=args.seed)
    try:
        if args.command == "demo":
            rng = random.Random(7)
            base = [(rng.random(), rng.random()) for _ in range(1000)]
            items, a, b = base, lambda e: e[0] < 0.70, lambda e: e[0] < 0.70 or e[1] < 0.40
            if args.format == "text":
                print("Simulated: 1,000 examples, A passes about 70%, B fixes some of A's failures.\n")
        elif args.command == "replay":
            left, right = read_scores(args.a, args.key), read_scores(args.b, args.key)
            if left.keys() != right.keys():
                odd = sorted(left.keys() ^ right.keys())
                raise ValueError(f"the files cover different ids ({len(odd)} unmatched, for example {odd[0]}). "
                                 "Score failures as 0 instead of leaving them out.")
            items, a, b = sorted(left), left.__getitem__, right.__getitem__
        else:
            items = read_jsonl(args.data)
            a, b = command_scorer(args.a, args.timeout), command_scorer(args.b, args.timeout)
            options["workers"] = args.workers
            options["on_update"] = lambda done, total: print(f"\r{done}/{total} examples", end="", file=sys.stderr)
        result = compare(items, a, b, **options)
        if args.command == "run":
            print(file=sys.stderr)
    except (ValueError, OSError, subprocess.TimeoutExpired) as err:
        print(f"evalstop: {err}", file=sys.stderr)
        return EXIT["error"]
    print(report(result, len(items), args.format))
    if result.verdict == "UNDECIDED":
        return EXIT["undecided"]
    return EXIT["pass" if result.passed else "fail"]
