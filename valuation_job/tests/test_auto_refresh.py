import json, os, subprocess, sys, types
import pytest

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, VJ)
import auto_refresh  # noqa: E402

COMMON = '''import os
RF_USD = 0.0492
RF_USD_NOTE = ("Source: 10Y UST 4.92% par yield 2026-11-20 (home.treasury.gov daily treasury par yield curve, accessed 2026-11-21). "
               "Was 5.15% (2026-11-13); moved -23bp (>10bp rule), updated by weekly job 2026-11-21.")
ERP = 0.065
'''

OUT_OK = """TKA_Comps_2026-11-26.xlsx success 0 
TKA_DCF_Model_2026-11-26.xlsx success 0 
  TKA Bear: today $61.5 (perp $60.0 / exit $63.0), upside -0.8, end
  TKA Base: today $101.5 (perp $100.0 / exit $103.0), upside -0.14
   sensitivity centers: [101.5, 101.5, 101.5] errors-free: True
  TKA Bull: today $151.5 (perp $150.0 / exit $153.0), upside 0.63
"""


@pytest.fixture
def vj(tmp_path, monkeypatch):
    j = tmp_path / "valuation_job"; (j / "builders").mkdir(parents=True); (j / "logs").mkdir()
    (j / "builders" / "market_inputs.py").write_text(COMMON)
    (tmp_path / "tka").mkdir()
    json.dump({"owner_email": "o@example.com", "stocks": [
        {"ticker": "TKA", "folder": "tka", "yahoo": "TKA", "bear": 60.0, "base": 100.0, "bull": 150.0}]},
        open(j / "watchlist.json", "w"))
    monkeypatch.setenv("VJ_DIR", str(j)); monkeypatch.setenv("VAL_TODAY", "2026-11-26")
    return j


def test_update_rf_only_beyond_10bp(vj):
    assert auto_refresh.update_rf(0.0499, "2026-11-25") is False
    assert "RF_USD = 0.0492" in (vj / "builders" / "market_inputs.py").read_text()
    assert auto_refresh.update_rf(0.0505, "2026-11-25") is True
    s = (vj / "builders" / "market_inputs.py").read_text()
    assert "RF_USD = 0.0505" in s and "ERP = 0.065" in s and "Was 4.92%" in s and "+13bp" in s
    ns = {}; exec(s, ns); assert ns["RF_USD"] == 0.0505 and "2026-11-25" in ns["RF_USD_NOTE"]
    assert (vj / "builders" / "market_inputs.py.bak_2026-11-26").exists()


def fake_run(out, rc=0):
    return lambda *a, **k: types.SimpleNamespace(stdout=out, stderr="", returncode=rc)


def test_refresh_ok(vj, monkeypatch):
    monkeypatch.setattr(auto_refresh.subprocess, "run", fake_run(OUT_OK))
    r = auto_refresh.refresh("TKA", price=90.5)
    assert r["status"] == "OK" and (r["bear"], r["base"], r["bull"]) == (61.5, 101.5, 151.5)
    assert r["price"] == 90.5 and r["model_files"][0].endswith("tka/TKA_DCF_Model_2026-11-26.xlsx")


def test_failed_gate_keeps_old_values(vj, monkeypatch):
    bad = OUT_OK.replace("Bear: today $61.5", "Bear: today $500.00")
    monkeypatch.setattr(auto_refresh.subprocess, "run", fake_run(bad))
    before = (vj / "watchlist.json").read_text()
    r = auto_refresh.refresh("TKA", price=90.5)
    assert r["status"] == "FAILED" and "Bear > Base" in r["reason"]
    assert (vj / "watchlist.json").read_text() == before


@pytest.mark.parametrize("mutate,why", [
    (lambda s: s.replace("DCF_Model_2026-11-26.xlsx success 0", "DCF_Model_2026-11-26.xlsx errors_found 3"), "recalc"),
    (lambda s: s.replace("[101.5, 101.5, 101.5]", "[101.5, 380.0, 101.5]"), "sensitivity"),
    (lambda s: s.replace("Bull: today $151.5", "Bull: today $-1.0"), "negative"),
    (lambda s: s.split("  TKA Bull")[0], "cases"),
])
def test_other_gates(vj, monkeypatch, mutate, why):
    monkeypatch.setattr(auto_refresh.subprocess, "run", fake_run(mutate(OUT_OK)))
    r = auto_refresh.refresh("TKA", price=90.5)
    assert r["status"] == "FAILED" and why in r["reason"]


def test_prerun_backup_of_same_day_files(vj, monkeypatch):
    f = vj.parent / "tka" / "TKA_DCF_Model_2026-11-26.xlsx"; f.write_text("old")
    monkeypatch.setattr(auto_refresh.subprocess, "run", fake_run(OUT_OK))
    auto_refresh.refresh("TKA", price=90.5)
    backups = [p.name for p in (vj.parent / "tka").iterdir() if "_prerun" in p.name]
    assert len(backups) == 1 and backups[0].startswith("TKA_DCF_Model_2026-11-26_prerun") and backups[0].endswith(".xlsx")


def test_run_price_unavailable_is_failed(vj, monkeypatch):
    json.dump({"date": "2026-11-26", "mode": "targeted", "opus": [], "second_opinion": None,
               "tickers": {"TKA": {"route": "auto", "why": ["price -17%"]}}}, open(vj / "logs" / "route_2026-11-26.json", "w"))
    monkeypatch.setattr(auto_refresh, "fetch_market", lambda t: {"closes": {}, "close_dates": {}, "ust10y": None,
                                                                 "ust10y_date": None, "errors": ["TKA close: 404"]})
    monkeypatch.setattr(auto_refresh, "write_entries", lambda m, t: None)
    out = auto_refresh.run()
    assert out["results"][0]["status"] == "FAILED" and "price unavailable" in out["results"][0]["reason"]
    assert out["rf_changed"] is False
    assert json.load(open(vj / "logs" / "auto_2026-11-26.json")) == out


def test_apply_helper(vj):
    json.dump({"rf_changed": False, "results": []}, open(vj / "logs" / "auto_2026-11-26.json", "w"))
    good = {"ticker": "TKB", "status": "OK", "model_files": ["x"], "price": 60, "bear": 20, "base": 70, "bull": 150,
            "input_changes": [], "proposed_assumption_changes": [], "concerns": []}
    p = vj / "logs" / "helper_TKB_2026-11-26.json"; p.write_text("noise before " + json.dumps(good) + " after")
    auto_refresh.apply_helper(str(p))
    bad = dict(good, ticker="TKF", bear=90)
    q = vj / "logs" / "helper_TKF_2026-11-26.json"; q.write_text(json.dumps(bad))
    auto_refresh.apply_helper(str(q))
    z = vj / "logs" / "helper_tkh_2026-11-26.json"; z.write_text("I could not finish")
    auto_refresh.apply_helper(str(z), ticker="TKH")
    res = {r["ticker"]: r for r in json.load(open(vj / "logs" / "auto_2026-11-26.json"))["results"]}
    assert res["TKB"]["status"] == "OK" and res["TKB"]["source"] == "helper"
    assert res["TKF"]["status"] == "FAILED" and "Bear > Base" in res["TKF"]["reason"]
    assert res["TKH"]["status"] == "FAILED" and "unparseable" in res["TKH"]["reason"]
