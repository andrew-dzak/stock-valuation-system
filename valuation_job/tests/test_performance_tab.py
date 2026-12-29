"""Performance tab: which set opens first, the verdict line, and one set's forecasts at a time (runs the page's own code)."""
import json
import os
import re
import shutil
import subprocess

import pytest

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node not installed")
P = {"min_days": 20, "verdict_days": 180}


def js(expr, **data):
    html = open(os.path.join(VJ, "dashboard", "template.html")).read()
    code = re.search(r"const MIN_SCORED.*?(?=function renderPerf)", html, re.S).group(0)
    setup = "".join(f"const {k} = {json.dumps(v)};" for k, v in data.items())
    r = subprocess.run([NODE, "-e", f"{code}\n{setup}\nconsole.log(JSON.stringify({expr}))"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def s(version, month, scored, days=30, **kw):
    g = {"n": 10, "mean": 0.0}
    return dict({"version": version, "month": month, "scored": scored, "n": 35, "days": days, "rank": 0.0, "cheap": g, "expensive": g}, **kw)


OLD = [s("pre-x", "2026-12", 1), s("pre-x", "2026-11", 28)]


@pytest.mark.parametrize("sets,month", [
    ([s("new", "2027-06", 35), s("new", "2027-01", 35), s("new", "2026-12", 35)] + OLD, "2026-12"),  # longest record
    ([s("new", "2027-01", 0), s("new", "2026-12", 35)] + OLD, "2026-12"),
    ([s("new", "2026-12", 0)] + OLD, "2026-11"),  # current model too new: the old one's full set
    ([s("new", "2026-12", 0)], "2026-12")])
def test_default_set(sets, month):
    assert js("pickSet(sets, null).month", sets=sets) == month


def test_clicked_set_wins():
    assert js("pickSet(sets, 'new|2027-06').month", sets=[s("new", "2027-06", 0), s("new", "2026-12", 35)]) == "2027-06"


def test_verdict():
    good = dict(rank=0.3, cheap={"n": 9, "mean": 0.1}, expensive={"n": 9, "mean": 0.0})
    v = lambda x: js("verdict(x, P)", x=x, P=P)
    assert v(s("n", "m", 0, 3)) == "These predictions are 3 days old. Scores start after 20 days."
    assert v(s("n", "m", 1, n=4)) == "Only 1 of these 4 holdings has a score so far: too few to judge the model."
    assert "not picked the winners. Too early" in v(s("n", "m", 35, 40))
    assert v(s("n", "m", 35, 200, **good)) == "After 200 days, cheap-rated holdings are ahead of expensive-rated ones."


def test_forecasts_of_one_set_only():
    fc = [{"ticker": "TKE", "version": "new", "frozen": d} for d in ("2026-12-26", "2027-01-04")]
    assert js("setForecasts(P, x)", P={"forecasts": fc}, x=s("new", "2027-01", 0)) == fc[1:]
