"""Command line: evalstop demo | replay | run"""
from __future__ import annotations

import argparse
import json
import os
import random
import shlex
import signal
import subprocess
import sys
import warnings
from pathlib import Path
from typing import Dict, List, Optional

from . import __version__
from .core import Result, examples_needed
from .runner import compare

EXIT = {"pass": 0, "fail": 1, "error": 2, "undecided": 3}

MEANING = {
    "BETTER": "B is better than A.",
    "WORSE": "B is worse than A.",
    "WORSE no-regression": "B is worse than A by more than your margin.",
    "SAME": "B and A are the same, within your margin.",
    "SAFE": "B is not worse than A by more than your margin.",
    "NO_GAIN": "B does not beat A by more than your margin.",
    "UNDECIDED": "Not enough evidence. Add examples or accept a wider margin.",
}


def read_jsonl(path: str) -> List[dict]:
    rows = []
    # utf-8-sig: Windows tools add a BOM. split("\n"): splitlines() also breaks inside JSON strings.
    for number, line in enumerate(Path(path).read_text(encoding="utf-8-sig").split("\n"), 1):
        if line.strip():
            try:
                row = json.loads(line)
            except json.JSONDecodeError as err:
                raise ValueError(f"{path}:{number}: not valid JSON ({err.msg})") from None
            except (RecursionError, ValueError):
                raise ValueError(f"{path}:{number}: JSON is nested too deeply or holds a huge number") from None
            if not isinstance(row, dict):
                raise ValueError(f"{path}:{number}: expected a JSON object")
            rows.append(row)
    return rows


def read_scores(path: str, key: str) -> Dict[str, float]:
    scores: Dict[str, float] = {}
    for row in read_jsonl(path):
        if "id" not in row or key not in row:
            raise ValueError(f'{path}: every line needs "id" and "{key}"')
        if isinstance(row["id"], bool) or not isinstance(row["id"], (str, int)):
            raise ValueError(f'{path}: "id" must be text or a whole number')
        # Check every score now. Otherwise stopping early could hide a broken file.
        if not isinstance(row[key], (bool, int, float)) or not 0 <= row[key] <= 1:
            raise ValueError(f'{path}: "{key}" for id {row["id"]} must be true, false or a number from 0 to 1')
        if str(row["id"]) in scores:
            raise ValueError(f'{path}: duplicate id {row["id"]}')
        scores[str(row["id"])] = float(row[key])
    return scores


def command_scorer(name: str, command: str, timeout: float, retries: int, retried: list):
    """Errors name the command as A or B, never its text, which may hold an API key."""
    if not command.strip():
        raise ValueError(f"command {name} is empty")
    windows = os.name == "nt"
    argv = command if windows else shlex.split(command)  # Windows parses it itself

    def once(example: dict) -> float:
        # A session of its own, so a timeout also stops anything the command started.
        with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              encoding="utf-8", errors="replace", start_new_session=not windows) as process:
            try:
                out, err = process.communicate(json.dumps(example), timeout=timeout)
            except BaseException as error:
                stop(process)
                if isinstance(error, subprocess.TimeoutExpired):
                    raise ValueError(f"command {name} took longer than {timeout:g} seconds") from None
                raise
        if process.returncode:
            raise ValueError(f"command {name} failed with code {process.returncode}: {err.strip()[-300:]}")
        try:
            value = float(out.strip().splitlines()[-1])
        except (IndexError, ValueError):
            raise ValueError(f"command {name} must print a score from 0 to 1 on its last line") from None
        if not 0 <= value <= 1:
            raise ValueError(f"command {name} printed {value:g}, but a score must be from 0 to 1")
        return value

    def score(example: dict) -> float:
        for left in range(retries, -1, -1):
            try:
                return once(example)
            except ValueError:
                if not left:
                    raise
                retried.append(name)
        raise AssertionError("unreachable")

    return score


def stop(process: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.kill()


def report(result: Result, total: int, fmt: str) -> str:
    if fmt == "json":
        return json.dumps({**result.to_dict(), "available": total}, indent=2)
    saved = 1 - result.used / total
    meaning = MEANING.get(f"{result.verdict} {result.goal}", MEANING[result.verdict])
    if result.verdict == "UNDECIDED" and result.target == "future examples":
        need = examples_needed(result.margin, 1 - result.confidence)
        if need is None or need > total:
            least = f"at least {need}" if need else "over 100,000"
            meaning += f" With this margin, even two identical versions need {least} examples."
    rows = [
        ("Verdict", f"{result.verdict}: {meaning}"),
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
    shared.add_argument("--undecided", choices=["fail", "pass"], default="fail",
                        help="exit code when there is not enough evidence: fail (3) or pass (0)")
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
    run.add_argument("--retries", type=int, default=0, help="extra tries when a command fails (default 0)")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    options = dict(margin=args.margin, alpha=args.alpha, goal=args.goal,
                   whole_dataset=args.whole_dataset, seed=args.seed)
    retried: list = []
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
            if args.timeout <= 0 or args.retries < 0:
                raise ValueError("timeout must be above 0 and retries cannot be negative")
            a, b = (command_scorer(n, c, args.timeout, args.retries, retried) for n, c in (("A", args.a), ("B", args.b)))
            options["workers"] = args.workers
            options["on_update"] = lambda done, total: print(f"\r{done}/{total} examples", end="", file=sys.stderr)
        with warnings.catch_warnings(record=True) as notes:
            warnings.simplefilter("always")
            result = compare(items, a, b, **options)
        if args.command == "run":
            print(file=sys.stderr)
        if retried:
            print(f"evalstop: warning: {len(retried)} failed attempt{'s were' if len(retried) > 1 else ' was'} retried "
                  f"(A: {retried.count('A')}, B: {retried.count('B')}). If failures are part of how your AI behaves, "
                  "score them 0 instead.", file=sys.stderr)
        for note in notes:
            print(f"evalstop: warning: {note.message}", file=sys.stderr)
    except KeyboardInterrupt:
        print("\nevalstop: stopped by you, no verdict", file=sys.stderr)
        return EXIT["error"]
    except Exception as err:  # exit code 1 means "B is worse", so a crash must never use it
        expected = isinstance(err, (ValueError, TypeError, OSError))
        print(f"evalstop: {err if expected and str(err) else f'{type(err).__name__}: {err}'}", file=sys.stderr)
        return EXIT["error"]
    print(report(result, len(items), args.format))
    if result.verdict == "UNDECIDED":
        return EXIT["undecided" if args.undecided == "fail" else "pass"]
    return EXIT["pass" if result.passed else "fail"]
