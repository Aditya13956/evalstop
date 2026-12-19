"""One test for every bug found in the 0.2.0 audit, plus fuzzing with a fixed seed."""
import json
import os
import random
import subprocess
import sys
import time

import pytest

from evalstop import Gate, compare, examples_needed
from evalstop.cli import main


def save(path, rows, encoding="utf-8"):
    path.write_bytes("\n".join(json.dumps(r, ensure_ascii=False) for r in rows).encode(encoding))
    return str(path)


def scores(n=300, value=1, **extra):
    return [{"id": i, "score": value, **extra} for i in range(n)]


@pytest.fixture
def good(tmp_path):
    return save(tmp_path / "good", scores())


def test_windows_bom_is_accepted(tmp_path, good):
    assert main(["replay", save(tmp_path / "a", scores(), "utf-8-sig"), good]) == 0


def test_unicode_line_separator_inside_text(tmp_path, good):
    assert main(["replay", save(tmp_path / "a", scores(note="a\u2028b\x85c")), good]) == 0


@pytest.mark.parametrize("line", ['{"id": 0, "score": 1' + "0" * 400 + "}", "[" * 100_000, '{"id": 0, "score": ' + "9" * 5000 + "}",
                                  '{"id": 0, "score": NaN}', '{"id": null, "score": 1}', '{"id": [1], "score": 1}', "[1]"])
def test_hostile_lines_are_errors_not_verdicts(tmp_path, line):
    path = tmp_path / "a"
    path.write_text(line)
    assert main(["replay", str(path), str(path)]) == 2  # 1 would mean "B is worse"


def test_one_bad_score_is_caught_wherever_it_is(tmp_path):
    zero = save(tmp_path / "z", scores(value=0))
    bad = save(tmp_path / "b", scores(299) + [{"id": 299, "score": 87}])
    assert {main(["replay", zero, bad, "--seed", str(s)]) for s in range(10)} == {2}


def test_accepted_loss_does_not_block_a_release():
    gate = Gate(margin=0.05, goal="no-regression")
    while not gate.decided:
        gate.add(0.50, 0.47)
    assert gate.verdict == "SAFE"


def test_real_regression_is_blocked():
    rng, gate = random.Random(0), Gate(margin=0.05, goal="no-regression")
    while not gate.decided:
        gate.add(1, rng.random() < 0.7)
    assert gate.verdict == "WORSE" and not gate.result().passed


def test_undecided_explains_itself_and_can_pass(tmp_path, capsys):
    path = save(tmp_path / "a", scores(50))
    assert main(["replay", path, path]) == 3
    assert f"at least {examples_needed()}" in capsys.readouterr().out
    assert main(["replay", path, path, "--undecided", "pass"]) == 0


def test_async_and_missing_scores_are_explained():
    async def scorer(x):
        return 1
    with pytest.raises(TypeError, match="async"):
        compare([1], scorer, lambda x: 1)
    with pytest.raises(TypeError, match="NoneType"):
        compare([1], lambda x: None, lambda x: 1)


def test_sorted_data_triggers_a_warning():
    gate = Gate()
    for i in range(400):
        gate.add(i >= 200, i < 200)
    with pytest.warns(RuntimeWarning, match="shuffle"):
        gate.result()


def test_size_must_be_whole():
    with pytest.raises(ValueError):
        Gate(size=10.5)


def run(data, a, *more):
    return main(["run", "--data", data, "--a", a, "--b", f'"{sys.executable}" -c "print(1)"', *more])


def test_errors_never_print_the_command(good, capsys):
    assert run(good, f'"{sys.executable}" -c "raise SystemExit(1)" --key sk-SECRET') == 2
    assert run(good, "no-such-program-xyz") == 2
    assert run(good, "  ") == 2
    assert run(good, f'"{sys.executable}" -c "print(7)"') == 2
    assert "SECRET" not in capsys.readouterr().err


@pytest.mark.skipif(os.name == "nt", reason="uses a POSIX shell")
def test_timeout_also_stops_grandchildren(tmp_path, good):
    script = tmp_path / "slow.sh"
    script.write_text(f"sleep 30 &\necho $! > {tmp_path}/pid\nwait\n")
    start = time.time()
    assert run(good, f"sh {script}", "--timeout", "1") == 2
    assert time.time() - start < 10
    time.sleep(0.3)
    state = subprocess.run(["ps", "-o", "stat=", "-p", (tmp_path / "pid").read_text().strip()], capture_output=True, text=True)
    assert state.stdout.strip() in ("", "Z", "Zs")


def test_retries_recover_from_a_flaky_command(tmp_path):
    data = save(tmp_path / "d", [{"x": 1}])
    script = tmp_path / "flaky.py"
    script.write_text("import pathlib\np = pathlib.Path(__file__).with_name('tried')\n"
                      "if not p.exists():\n    p.touch()\n    raise SystemExit(1)\nprint(1)\n")
    command = f'"{sys.executable}" "{script}"'
    assert run(data, command) == 2
    (tmp_path / "tried").unlink()
    assert run(data, command, "--retries", "1") == 3  # one example: undecided, but no error


@pytest.mark.parametrize("seed", range(60))
def test_fuzz_invariants(seed):
    rng = random.Random(seed)
    n = rng.randint(1, 250)
    size = n if seed % 2 else None
    gate = Gate(rng.choice([0.01, 0.05, 0.3]), rng.choice([0.01, 0.05, 0.2]), Gate.GOALS[seed % 3], size)
    seen = set()
    for _ in range(n):
        gate.add(rng.choice([0, 1, rng.random()]), rng.choice([0, 1, rng.random()]))
        seen.add(gate.verdict)
    r = gate.result()
    assert len(seen - {"UNDECIDED"}) <= 1  # a verdict never changes
    assert -1 <= r.low <= r.high <= 1 and r.used == n
    if r.verdict == "BETTER":
        assert r.low > -1e-3
    if r.verdict == "SAFE":
        assert r.low > -r.margin - 1e-3
    if r.verdict == "WORSE":
        assert r.high < (-r.margin if r.goal == "no-regression" else 0) + 1e-3
    json.dumps(r.to_dict(), allow_nan=False)


@pytest.mark.parametrize("a,b", [(0.5, 1.01), (0.5, -0.01), (1.01, 0.5), (0.5, float("inf"))])
def test_both_scores_are_checked(a, b):
    with pytest.raises(ValueError):
        Gate().add(a, b)


def test_whole_dataset_option_reaches_the_gate():
    result = compare(range(60), lambda x: 1, lambda x: 1, whole_dataset=True)
    assert result.verdict == "SAME" and result.target == "this dataset"


def test_failed_command_is_an_error_even_if_it_printed_a_score(good):
    assert run(good, f'"{sys.executable}" -c "print(1); raise SystemExit(5)"') == 2


def test_retried_failures_are_reported(tmp_path, capsys):
    data = save(tmp_path / "d", [{"x": 1}])
    script = tmp_path / "flaky.py"
    script.write_text("import pathlib\np = pathlib.Path(__file__).with_name('tried')\n"
                      "if not p.exists():\n    p.touch()\n    raise SystemExit(1)\nprint(1)\n")
    run(data, f'"{sys.executable}" "{script}"', "--retries", "1")
    assert "1 failed attempt was retried" in capsys.readouterr().err
    run(data, f'"{sys.executable}" "{script}"', "--retries", "1")
    assert "retried" not in capsys.readouterr().err


def test_unexpected_errors_name_their_type(monkeypatch, capsys):
    def broken(*args, **kwargs):
        raise KeyError("boom")
    monkeypatch.setattr("evalstop.cli.compare", broken)
    assert main(["demo"]) == 2
    assert "KeyError" in capsys.readouterr().err
