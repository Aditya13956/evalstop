import json
import sys

import pytest

from evalstop.cli import main


def write(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return str(path)


def scores(tmp_path, name, fn, n=500):
    return write(tmp_path / name, [{"id": i, "score": fn(i)} for i in range(n)])


def test_demo(capsys):
    assert main(["demo"]) == 0
    assert "BETTER" in capsys.readouterr().out


def test_replay_exit_codes(tmp_path, capsys):
    good, bad = scores(tmp_path, "g", lambda i: True), scores(tmp_path, "b", lambda i: i % 2)
    assert main(["replay", bad, good, "--format", "json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["verdict"] == "BETTER" and out["used"] < out["available"] == 500
    assert main(["replay", good, bad]) == 1
    assert main(["replay", scores(tmp_path, "x", lambda i: i % 2, 4), scores(tmp_path, "y", lambda i: 1, 4)]) == 3


def test_missing_ids_are_an_error(tmp_path, capsys):
    assert main(["replay", scores(tmp_path, "a", lambda i: 1, 5), scores(tmp_path, "b", lambda i: 1, 6)]) == 2
    assert "different ids" in capsys.readouterr().err


@pytest.mark.parametrize("text", ["{bad", '{"id": 1}', '{"id": 1, "score": "high"}', '{"id":1,"score":1}\n{"id":1,"score":1}'])
def test_bad_files(tmp_path, text):
    path = tmp_path / "a"
    path.write_text(text)
    assert main(["replay", str(path), str(path)]) == 2


def test_run_commands(tmp_path, capsys):
    data = write(tmp_path / "d", [{"x": i} for i in range(200)])
    py = f'"{sys.executable}" -c '
    zero, one = py + '"print(0)"', py + '"import sys,json; json.load(sys.stdin); print(1)"'
    assert main(["run", "--data", data, "--a", zero, "--b", one, "--workers", "4", "--format", "markdown"]) == 0
    assert "| Verdict | BETTER" in capsys.readouterr().out
    assert main(["run", "--data", data, "--a", zero, "--b", py + '"print()"']) == 2
