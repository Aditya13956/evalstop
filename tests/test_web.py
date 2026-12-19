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
