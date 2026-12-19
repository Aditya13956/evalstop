"""The website's JavaScript must give the same answers as the Python package."""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from evalstop import Gate

JS = Path(__file__).parents[1] / "docs" / "evalstop.js"


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_javascript_matches_python():
    rng, cases = random.Random(0), []
    for i in range(60):
        pa, pb = rng.random(), rng.random()
        rows = [[int(rng.random() < pa), int(rng.random() < pb)] if i % 2 else [rng.random(), rng.random()]
                for _ in range(rng.randint(5, 150))]
        cases.append({"goal": Gate.GOALS[i % 3], "size": len(rows) if i % 4 == 0 else 0, "rows": rows})
    code = (f"const {{Gate}}=require({json.dumps(str(JS))}).evalstop;const c=JSON.parse(require('fs').readFileSync(0));"
            "console.log(JSON.stringify(c.map(k=>{const g=new Gate({goal:k.goal,size:k.size});"
            "for(const [a,b] of k.rows)g.add(a,b);return g.result()})))")
    out = subprocess.run(["node", "-e", code], input=json.dumps(cases), capture_output=True, text=True, check=True)
    for case, web in zip(cases, json.loads(out.stdout)):
        gate = Gate(goal=case["goal"], size=case["size"] or None)
        for a, b in case["rows"]:
            gate.add(a, b)
        r = gate.result()
        assert web["verdict"] == r.verdict
        assert web["low"] == pytest.approx(r.low) and web["high"] == pytest.approx(r.high)


def pair(a, b):
    code = (f"const {{pair}}=require({json.dumps(str(JS))}).evalstop;const [a,b]=JSON.parse(require('fs').readFileSync(0));"
            "let o;try{o=pair(a,b)}catch(e){o=e.message}console.log(JSON.stringify(o))")
    return json.loads(subprocess.run(["node", "-e", code], input=json.dumps([a, b]), capture_output=True, text=True, check=True).stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_website_reads_plain_lists():
    assert pair("pass\nFail\n0.5\n", "1\r\n0\r\nyes\r\n") == [[1, 1], [0, 0], [0.5, 1]]
    assert pair("score\n1\n0", "Score\n0\n1") == [[1, 0], [0, 1]]
    many = [str(i / 100) for i in range(50)]
    assert all(x == y for x, y in pair("\n".join(many), "\n".join(many)))
    assert pair('{"id":"b","score":1}\n{"id":"a","score":0}', '{"id":"a","score":1}\n{"id":"b","score":0}') == [[0, 1], [1, 0]]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
@pytest.mark.parametrize("a,b,says", [
    ("1\n\n0", "1\n0\n1", "line 2 is empty"),
    ("\n1", "1\n1", "line 1 is empty"),
    ("1\n0", "1", "2 scores and new version has 1"),
    ("85", "1", "above 1"),
    ("-1", "1", "not a score"),
    ("1e-1", "1", "not a score"),
    ("constructor", "1", "not a score"),
    ("1,0", "1", "not a score"),
    ("", "1", "Current version is empty"),
    ("1", '{"id":1,"score":1}', "same format"),
])
def test_website_rejects_unclear_lists(a, b, says):
    assert says in pair(a, b)
