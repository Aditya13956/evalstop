"""The statistics. No dependencies, and short enough to read in one sitting.

Idea: bet against "B is at most m better than A". If that claim is true, no betting
strategy can be expected to make money, so the chance that our wealth EVER reaches
1/alpha is at most alpha (Ville's inequality). That "ever" is what makes it safe to
look after every single example and stop whenever we like.
"""
from __future__ import annotations

import math
import warnings
from dataclasses import asdict, dataclass
from typing import List, Optional

BETTER, WORSE, SAME, SAFE = "BETTER", "WORSE", "SAME", "SAFE"
NO_GAIN, UNDECIDED = "NO_GAIN", "UNDECIDED"

# Bet sizes. Small bets suit small differences, large bets suit large ones.
# We split our money equally across all of them, so nobody has to choose.
_BETS = [0.01 * (95 ** (i / 23)) for i in range(24)]


class _Bettor:
    """Wealth from betting that mean(x) > m, for x in [0, 1]."""

    def __init__(self, m: float, size: Optional[int]):
        self.m, self.size = m, size
        self.logs = [0.0] * len(_BETS)
        self.seen, self.total, self.best = 0, 0.0, 0.0

    def add(self, x: float) -> None:
        m = self.m
        if self.size is not None:
            # Sampling a fixed dataset without replacement: the claim pins down the
            # mean of the examples that are still unseen.
            m = (self.size * self.m - self.total) / (self.size - self.seen)
        self.seen += 1
        self.total += x
        if self.size is not None and self.total > self.size * (self.m + 1e-9):
            self.best = math.inf  # already above m, whatever the unseen examples are
        if m <= 1e-12 or self.best == math.inf:
            return
        gain = x / m - 1.0
        self.logs = [w + math.log1p(b * gain) for w, b in zip(self.logs, _BETS)]
        top = max(self.logs)
        mean = math.fsum(math.exp(w - top) for w in self.logs) / len(self.logs)
        self.best = max(self.best, top + math.log(mean))


@dataclass(frozen=True)
class Result:
    verdict: str          # BETTER, WORSE, SAME, SAFE, NO_GAIN or UNDECIDED
    difference: float     # mean(B) - mean(A) on the examples seen
    low: float            # interval for the true difference, valid at any stopping time
    high: float
    used: int             # examples scored
    mean_a: float
    mean_b: float
    margin: float
    confidence: float
    goal: str
    target: str

    @property
    def passed(self) -> bool:
        wanted = (BETTER,) if self.goal == "improve" else (BETTER, SAME, SAFE)
        return self.verdict in wanted

    def to_dict(self) -> dict:
        return {**asdict(self), "passed": self.passed}


def _number(score) -> float:
    try:
        return float(score)
    except (TypeError, ValueError, OverflowError):
        kind = type(score).__name__
        if hasattr(score, "close") and hasattr(score, "send"):
            score.close()
            raise TypeError("the scorer is async; pass a normal function, for example "
                            "lambda x: asyncio.run(score(x))") from None
        raise TypeError(f"a score must be a number from 0 to 1, got {kind}") from None


def examples_needed(margin: float = 0.05, alpha: float = 0.05, limit: int = 100_000) -> Optional[int]:
    """Examples needed to clear two versions that behave identically. The best case for SAME and SAFE."""
    gate = Gate(margin, alpha, "no-regression")
    for n in range(1, limit + 1):
        if gate.add(1, 1) != UNDECIDED:
            return n
    return None


class Gate:
    """Feed paired scores one at a time; it tells you when you can stop.

    margin : smallest difference you care about (0.05 = 5 points)
    alpha  : chance of a wrong interval at ANY point in the run (0.05 = 95% confidence)
    goal   : "compare"       stop on BETTER, WORSE or SAME (within the margin)
             "improve"       stop on BETTER, WORSE or NO_GAIN (gain above the margin ruled out)
             "no-regression" stop on SAFE (not worse than the margin), BETTER, or
                             WORSE (worse by more than the margin)
    size   : None to generalise to future examples (default), or the dataset size to
             predict only what this exact dataset would say if you ran all of it
    """

    GOALS = ("compare", "improve", "no-regression")

    def __init__(self, margin: float = 0.05, alpha: float = 0.05,
                 goal: str = "compare", size: Optional[int] = None):
        if not 0 < margin < 1:
            raise ValueError("margin must be between 0 and 1")
        if not 0 < alpha < 1:
            raise ValueError("alpha must be between 0 and 1")
        if goal not in self.GOALS:
            raise ValueError(f"goal must be one of {self.GOALS}")
        if size is not None and (not isinstance(size, int) or size < 1):
            raise ValueError("size must be a whole number of at least 1")
        self.margin, self.alpha, self.goal, self.size = margin, alpha, goal, size
        self._bar = math.log(2 / alpha)  # alpha is split between the two directions
        self._xs: List[float] = []
        self._sum_a = self._sum_b = 0.0
        at = lambda d: (1 + d) / 2  # a difference in [-1, 1] mapped onto [0, 1]
        self._above = {d: _Bettor(at(d), size) for d in (-margin, 0.0)}
        self._below = {d: _Bettor(1 - at(d), size) for d in (-margin, 0.0, margin)}
        self.verdict = UNDECIDED

    def add(self, a: float, b: float) -> str:
        """Add the scores of A and B on the SAME example. Scores must be in [0, 1]."""
        a, b = _number(a), _number(b)
        if not (0 <= a <= 1 and 0 <= b <= 1):  # also rejects NaN
            raise ValueError(f"scores must be between 0 and 1, got {a} and {b}")
        if self.size is not None and len(self._xs) >= self.size:
            raise ValueError("more examples than the declared dataset size")
        x = (1 + b - a) / 2
        self._xs.append(x)
        self._sum_a += a
        self._sum_b += b
        for bettor in self._above.values():
            bettor.add(x)
        for bettor in self._below.values():
            bettor.add(1 - x)
        if self.verdict == UNDECIDED:  # the first verdict stands
            self.verdict = self._decide()
        return self.verdict

    @property
    def decided(self) -> bool:
        return self.verdict != UNDECIDED

    def _decide(self) -> str:
        won = lambda bettor: bettor.best >= self._bar
        if won(self._above[0.0]):
            return BETTER
        # A loss you said you can accept must not block a release.
        if won(self._below[-self.margin if self.goal == "no-regression" else 0.0]):
            return WORSE
        not_worse, not_better = won(self._above[-self.margin]), won(self._below[self.margin])
        if self.goal == "no-regression" and not_worse:
            return SAFE
        if self.goal == "compare" and not_worse and not_better:
            return SAME
        if self.goal == "improve" and not_better:
            return NO_GAIN
        return UNDECIDED

    def _bound(self, xs: List[float]) -> float:
        """Largest m that the bets have ruled out, found by bisection."""
        lo, hi = 0.0, 1.0
        for _ in range(14):
            mid = (lo + hi) / 2
            bettor = _Bettor(mid, self.size)
            for x in xs:
                bettor.add(x)
                if bettor.best >= self._bar:
                    break
            if bettor.best >= self._bar:
                lo = mid
            else:
                hi = mid
        return lo

    def result(self) -> Result:
        n = len(self._xs)
        if n == 0:
            raise ValueError("no examples were added")
        difference = (self._sum_b - self._sum_a) / n
        if n == self.size:  # the whole dataset was scored, so nothing is left to estimate
            low = high = difference
        else:
            low = 2 * self._bound(self._xs) - 1
            high = 1 - 2 * self._bound([1 - x for x in self._xs])
        if low > high + 1e-3:
            warnings.warn("The evidence contradicts itself. The examples are probably sorted or related; "
                          "shuffle them before adding them.", RuntimeWarning, stacklevel=2)
        return Result(self.verdict, difference, low, high, n,
                      self._sum_a / n, self._sum_b / n, self.margin, 1 - self.alpha,
                      self.goal, "future examples" if self.size is None else "this dataset")
