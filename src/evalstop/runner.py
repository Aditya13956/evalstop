"""Run two versions side by side on shuffled examples and stop when the answer is clear."""
from __future__ import annotations

import random
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Iterable, Optional

from .core import Gate, Result


def compare(examples: Iterable[Any], score_a: Callable[[Any], float], score_b: Callable[[Any], float],
            *, margin: float = 0.05, alpha: float = 0.05, goal: str = "compare",
            whole_dataset: bool = False, seed: int = 0, workers: int = 1,
            on_update: Optional[Callable[[int, int], None]] = None) -> Result:
    """Score examples with A and B until the verdict is clear.

    Order is always shuffled: stopping early on a sorted dataset gives wrong answers.
    If a scorer raises, the run stops with that error. Skipping failures silently would
    bias the comparison, so decide yourself what a failure scores (usually 0).
    """
    items = list(examples)
    if not items:
        raise ValueError("no examples")
    if workers < 1:
        raise ValueError("workers must be at least 1")
    random.Random(seed).shuffle(items)
    gate = Gate(margin, alpha, goal, len(items) if whole_dataset else None)
    with ThreadPoolExecutor(max_workers=2 * workers) as pool:
        for start in range(0, len(items), workers):
            batch = items[start:start + workers]
            jobs = [(pool.submit(score_a, x), pool.submit(score_b, x)) for x in batch]
            # Everything we paid for in this batch counts, even past the stopping point.
            for job_a, job_b in jobs:
                gate.add(job_a.result(), job_b.result())
            if on_update:
                on_update(start + len(batch), len(items))
            if gate.decided:
                break
    return gate.result()
