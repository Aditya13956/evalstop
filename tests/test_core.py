import math
import random

import pytest

from evalstop import Gate, compare


def stream(rng, p01, p10):
    """One paired result: p01 = only B right, p10 = only A right."""
    u = rng.random()
    return (0, 1) if u < p01 else (1, 0) if u < p01 + p10 else (1, 1)


def play(gate, rng, n, p01, p10):
    for _ in range(n):
        gate.add(*stream(rng, p01, p10))
        if gate.decided:
            break
    return gate


def test_finds_clear_winner_and_loser():
    assert play(Gate(), random.Random(1), 2000, 0.30, 0.05).verdict == "BETTER"
    assert play(Gate(), random.Random(1), 2000, 0.05, 0.30).verdict == "WORSE"


def test_identical_systems_are_called_same():
    gate = play(Gate(margin=0.05), random.Random(1), 2000, 0.0, 0.0)
    assert gate.verdict == "SAME"
    assert gate.result().used < 300


def test_goals():
    assert play(Gate(goal="no-regression"), random.Random(1), 2000, 0, 0).verdict == "SAFE"
    improve = play(Gate(goal="improve"), random.Random(1), 2000, 0, 0)
    assert improve.verdict == "NO_GAIN" and not improve.result().passed


def test_false_winner_rate_stays_below_alpha_with_constant_peeking():
    rng, wrong, runs = random.Random(3), 0, 400
    for _ in range(runs):
        wrong += play(Gate(margin=0.01), rng, 400, 0.1, 0.1).verdict in ("BETTER", "WORSE")
    assert wrong / runs <= 0.05


def test_interval_contains_truth_at_the_stopping_time():
    rng, missed, runs = random.Random(5), 0, 150
    for _ in range(runs):
        r = play(Gate(), rng, 400, 0.20, 0.10).result()
        missed += not (r.low <= 0.10 <= r.high)
    assert missed / runs <= 0.05


def test_mirror_symmetry():
    rng = random.Random(2)
    pairs = [(rng.random(), rng.random()) for _ in range(200)]
    one, two = Gate(), Gate()
    for a, b in pairs:
        one.add(a, b)
        two.add(b, a)
    x, y = one.result(), two.result()
    assert math.isclose(x.low, -y.high, abs_tol=1e-9) and math.isclose(x.difference, -y.difference)


@pytest.mark.parametrize("seed", range(20))
def test_whole_dataset_mode_is_exact_once_everything_is_seen(seed):
    rng = random.Random(seed)
    pairs = [stream(rng, 0.2, 0.2) for _ in range(60)]
    gate = Gate(margin=0.001, size=60)
    for a, b in pairs:
        gate.add(a, b)
    r = gate.result()
    truth = sum(b - a for a, b in pairs) / 60
    assert abs(r.low - truth) < 1e-3 and abs(r.high - truth) < 1e-3


@pytest.mark.parametrize("a,b", [(-0.1, 0), (0, 1.1), (float("nan"), 0)])
def test_bad_scores_are_rejected(a, b):
    with pytest.raises(ValueError):
        Gate().add(a, b)


@pytest.mark.parametrize("kw", [{"margin": 0}, {"alpha": 1}, {"goal": "x"}, {"size": 0}])
def test_bad_settings_are_rejected(kw):
    with pytest.raises(ValueError):
        Gate(**kw)


def test_empty_and_too_many():
    with pytest.raises(ValueError):
        Gate().result()
    gate = Gate(size=1)
    gate.add(0, 1)
    with pytest.raises(ValueError):
        gate.add(0, 1)


def test_runner_stops_early_and_stops_calling():
    calls = []
    result = compare(range(1000), lambda x: 0, lambda x: calls.append(x) or 1, workers=4)
    assert result.verdict == "BETTER" and len(calls) == result.used < 50


def test_runner_shuffles_sorted_data():
    # B only looks good on the first 100. Unshuffled, this would stop with a false BETTER.
    result = compare(range(1000), lambda x: x >= 100, lambda x: x < 100)
    assert result.verdict == "WORSE"


def test_scorer_errors_are_not_hidden():
    with pytest.raises(ZeroDivisionError):
        compare([1, 2], lambda x: 1, lambda x: 1 / 0)
