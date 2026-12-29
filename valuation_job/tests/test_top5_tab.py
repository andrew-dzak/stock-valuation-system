"""Top 5 quality tab: which stocks qualify and how they are ranked (runs the page's own code)."""
import json
import os
import re
import shutil
import subprocess

import pytest

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node not installed")


def top(alerts):
    html = open(os.path.join(VJ, "dashboard", "template.html")).read()
    code = re.search(r"const TOP_N.*?(?=let activeTab)", html, re.S).group(0)
    r = subprocess.run([NODE, "-e", f"{code}\nconsole.log(JSON.stringify(topPicks({json.dumps(alerts)})))"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def a(t, base, grade="Strong", close=100, bear=80, **kw):
    return dict({"ticker": t, "close": close, "bear": bear, "base": base, "asset_type": "stock",
                 "diagnostics": {"quality": {"grade": grade}}}, **kw)


def test_only_strong_stocks_ranked_by_upside():
    rows = [a("A", 110), a("B", 150), a("WATCH", 300, "Watch"), a("ETF", 300, asset_type="etf"), a("C", 130),
            {"ticker": "ONEOFF", "close": 10, "bear": 1, "base": 90, "asset_type": "stock"},
            a("D", 120), a("E", 140), a("F", 160), a("BELOW", 90)]
    assert [p["ticker"] for p in top(rows)] == ["F", "B", "E", "C", "D"]


def test_new_price_changes_the_order():
    assert [p["ticker"] for p in top([a("A", 150), a("B", 140)])] == ["A", "B"]
    assert [p["ticker"] for p in top([a("A", 150, close=130), a("B", 140)])] == ["B", "A"]


def test_figures():
    p, q, r = top([a("A", 150, xc={"status": "OK", "base": 112}), a("B", 140), a("C", 130, xc={"status": "FAILED"})])
    assert p["up"] == pytest.approx(0.5) and p["other"] == pytest.approx(0.12) and p["down"] == pytest.approx(-0.2)
    assert q["other"] is None and r["other"] is None


def test_fewer_than_five_or_none():
    assert len(top([a("A", 150)])) == 1
    assert top([a("A", 90)]) == []
