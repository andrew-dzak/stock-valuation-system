"""Tests for scorecard.py: scoring maths, append-only predictions, alerts and forecasts (no network)."""
import json
import os
import sys

import pytest

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, VJ)
import scorecard as sc  # noqa: E402


def ser(*pts):
    return {d: (c, a) for d, c, a in pts}


def pred(**k):
    return dict(dict(ticker="AAA", name="A", kind="stock", date="2026-01-02", price_date="2026-01-02", version="v1", currency="USD",
                     yahoo="AAA", price=100, bear=80, base=150, bull=200, forward_ey=0.1, forecast=None), **k)


PX = {"SPY": ser(("2026-01-02", 100, 100), ("2027-01-02", 110, 110)),
      "AAA": ser(("2026-01-02", 100, 100), ("2027-01-02", 118, 120)),
      "EEE": ser(("2026-01-02", 100, 100), ("2027-01-02", 100, 100)),
      "EURUSD=X": ser(("2026-01-02", 1.0, 1.0), ("2027-01-02", 1.1, 1.1))}


def test_returns_include_dividends_and_currency():
    r = sc.score_rows([pred(), pred(ticker="EEE", yahoo="EEE", currency="EUR")], PX, "2027-01-02", {})
    assert r[0]["ret"] == 0.2 and r[0]["vs_spy"] == 0.1 and r[0]["h"]["12m"] == 0.1 and r[0]["in_range"] is True
    assert r[1]["ret"] == 0.1 and r[1]["vs_spy"] == 0.0


def test_stock_without_prices_keeps_its_last_result():
    old = {"AAA|2026-01-02|v1": {"key": "AAA|2026-01-02|v1", "ret": -0.9, "days": 200}}
    r = sc.score_rows([pred()], {"SPY": PX["SPY"]}, "2027-01-02", old)
    assert r[0]["ret"] == -0.9 and r[0]["stale"]


def test_rank_correlation_direction_and_ties():
    assert sc.rank_corr([1, 2, 3, 4, 5], [10, 20, 30, 40, 50]) == 1
    assert sc.rank_corr([1, 2, 3, 4, 5], [5, 4, 3, 2, 1]) == -1
    assert sc.ranks([1, 1, 2]) == [0.5, 0.5, 2]


def test_young_predictions_are_not_averaged():
    r = [dict(version="v", date="2026-01-02", days=d, upside=0.1, vs_spy=0.5, forward_ey=None) for d in (5, 30)]
    s = sc.summarise(r)[0]
    assert s["n"] == 2 and s["scored"] == 1 and s["cheap"]["n"] == 1


def test_forecast_first_reported_figure_is_kept():
    p = pred(forecast={"since": "2025-12-31", "years": [{"end": "2026-12-31", "sales_growth": 0.21, "simple_growth": 0.1}]})
    f = lambda rev: {"AAA": {"years": [{"end": "2025-12-31", "rev": 100}, {"end": "2026-12-28", "rev": rev}]}}
    a = sc.score_forecasts([p], f(110), [])
    assert a[0]["error"] == 0.1 and a[0]["simple_error"] == 0
    assert sc.score_forecasts([p], f(150), a) == a
    assert sc.score_forecasts([p], {"AAA": {"years": [{"end": "2025-12-31", "rev": 100}]}}, []) == []


def test_alert_logs_once_until_price_recovers(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "VJ", str(tmp_path))
    s = dict(ticker="AAA", yahoo="AAA", alert_id="x", current_trigger=90, currency="USD", base=150)
    px = {"AAA": ser(("2026-01-01", 95, 95), ("2026-01-02", 89, 89), ("2026-01-03", 88, 88), ("2026-01-04", 95, 95), ("2026-01-05", 85, 85))}
    for d in range(1, 6):
        log = sc.log_alerts([s], px, f"2026-01-0{d}")
    assert [(e["event"], e["date"][-1]) for e in log] == [("hit", "2"), ("reset", "4"), ("hit", "5")]
    assert sc.log_alerts([dict(s, ticker="P", alert_paused="yes")], px, "2026-01-05") == log


def test_freeze_is_monthly_append_only_and_all_or_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "VJ", str(tmp_path))
    monkeypatch.setattr(sc, "forward_eps", lambda x: {})
    st = dict(ticker="AAA", name="A", yahoo="AAA", currency="USD", bear=80, base=150, bull=200, current_trigger=90, model_file="none.xlsx")
    (tmp_path / "watchlist.json").write_text(json.dumps({"regime": {"epoch_date": "v1"}, "stocks": [st, dict(st, ticker="BBB", yahoo="BBB")]}))
    monkeypatch.setattr(sc, "fetch", lambda s, r="": PX["AAA"] if s == "AAA" else 1 / 0)
    with pytest.raises(SystemExit):
        sc.freeze("2026-01-02", [])
    p = tmp_path / "performance" / "predictions.jsonl"
    assert not p.exists()
    monkeypatch.setattr(sc, "fetch", lambda s, r="": PX["AAA"])
    assert len(sc.freeze("2026-01-02", [])) == 2
    first = p.read_text()
    assert sc.freeze("2026-01-20", sc.read_jsonl(p)) == [] and sc.freeze("2026-01-02", sc.read_jsonl(p), force=True) == []
    sc.freeze("2026-02-02", sc.read_jsonl(p))
    assert p.read_text().startswith(first) and len(sc.read_jsonl(p)) == 4


def test_dashboard_script_is_valid_javascript(tmp_path):
    import re
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    html = open(os.path.join(VJ, "dashboard", "template.html")).read()
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert scripts
    for i, s in enumerate(scripts):
        f = tmp_path / f"s{i}.js"
        f.write_text(s)
        r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
