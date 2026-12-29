"""Unit tests for the Top 3 valuation system upgrades:
1. Pure-Python DCF evaluator & Reverse DCF solver (builders/diagnostics.py)
2. Value-Trap / Quality Scorecard + Model Momentum (momentum.py)
3. Clean DCF Excel sections, regime knob in compose_email.py
"""
import copy
import importlib
import json
import os
import subprocess
import sys

import pytest
from openpyxl import load_workbook

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILDERS = os.path.join(VJ, "builders")
RECALC = os.path.join(BUILDERS, "recalc", "recalc.py")
sys.path.insert(0, BUILDERS)
sys.path.insert(0, VJ)

from cfg_common import case  # noqa: E402
from dcf_engine import build  # noqa: E402
from diagnostics import analyze_cfg, compute_model_risk, eval_dcf, margin_swing, solve_reverse_dcf  # noqa: E402
import momentum  # noqa: E402


def _recalc(path):
    res = subprocess.run(["python3", RECALC, path, "90"], capture_output=True, text=True)
    out = res.stdout
    return json.loads(out[out.index("{"):])


def _syn_cfg(**overrides):
    cfg = dict(
        name="Test Corp", short="Test", ticker="TST", folder="tst",
        date="2026-12-26", fye="Dec 31", base_label="FY2026E", base_fye="2026,12,31",
        years=["FY2027E", "FY2028E", "FY2029E", "FY2030E", "FY2031E"],
        rev_mode="growth", opex_mode="pct", capex_mode="pct",
        price=50.0, price_note="Test.", shares=100.0, shares_note="Test.", dilution=[],
        bridge=[("Cash", 500.0, "Cash.", False), ("Debt", 1000.0, "Debt.", True)],
        base=dict(rev=1000.0, rev_note="Rev.", gm=0.60, gm_note="GM."),
        wacc=dict(beta=1.10, beta_note="Beta.", kd_spread=0.015, kd_note="Spread."),
        cases={
            "BEAR": case([[0.03] * 5, [0.55] * 5, [0.15] * 5, [0.10] * 5, [0.05] * 5, [0.0] * 5,
                          [0.05] * 5, [0.03] * 5, [0.08] * 5, 0.21, 0.0, 0.02, 8.0], ["w"] * 13),
            "BASE": case([[0.10, 0.09, 0.08, 0.06, 0.05], [0.60] * 5, [0.14] * 5, [0.10] * 5, [0.04] * 5, [0.0] * 5,
                          [0.05] * 5, [0.03] * 5, [0.08] * 5, 0.21, 0.0, 0.03, 12.0], ["w"] * 13),
            "BULL": case([[0.14] * 5, [0.64] * 5, [0.12] * 5, [0.09] * 5, [0.04] * 5, [0.0] * 5,
                          [0.05] * 5, [0.03] * 5, [0.08] * 5, 0.21, 0.0, 0.035, 16.0], ["w"] * 13),
        },
        peers=[dict(name="Peer", tk="PA", rev=2000, gm=0.55, ebitda=500, mcap=5000, ev=5200, ni=300,
                    src="src", px_date="2026-12-26")],
        target_ltm=dict(rev=1000, gm=0.60, ebitda=300, mcap=5000, ev=5500, ni=200, src="src"),
        comps_title="TEST", comps_notes=["note"],
    )
    cfg.update(overrides)
    return cfg


@pytest.mark.parametrize("opts", [
    {},
    {"base_fye": "2026,7,31", "bs_date": "2026,10,31"},
    {"nol_start": (400.0, "NOL")},
    {"term_norm": {"mode": "capex", "norm_nwc": True, "term_erp": 0.055, "term_beta": 1.0}},
    {"claims": [("Warrant", 15.0, 20.0, "W1"), ("Warrant2", 10.0, 50.0, "W2")]},
    {"winddown": [("PP&E salvage", 200.0, "S")]},
    {"case_haircut": {"BASE": (0.10, "Haircut")}},
])
def test_eval_dcf_matches_excel_synthetic(tmp_path, opts):
    cfg = _syn_cfg(**opts)
    _, dp, refs = build(cfg, root=str(tmp_path))
    rj = _recalc(dp)
    assert rj["status"] == "success" and rj.get("total_errors", 0) == 0
    wb = load_workbook(dp, data_only=True)
    d = wb["DCF"]
    xl_base = d[f"C{refs['px']}"].value
    py_res = eval_dcf(cfg, "BASE")
    assert abs(py_res["px"] - xl_base) < 0.02, f"py={py_res['px']} vs xl={xl_base}"
    # Verify new Excel sections exist and sensitivity centers still match Base
    titles = [str(d.cell(r, 1).value or "") for r in range(1, refs["s1"])]
    assert any("REVERSE DCF" in t for t in titles)
    assert any("MODEL RISK CHECKS" in t for t in titles)
    centers = [d[f"E{rr}"].value for rr in range(refs["s1"], refs["e3"] + 1)
               if d[f"E{rr}"].fill.fgColor.rgb in ("00BDD7EE", "FFBDD7EE")]
    assert len(centers) == 3 and all(abs(c - xl_base) < 0.015 for c in centers)


def test_reverse_dcf_growth_and_abs_and_edges():
    # Growth mode: set price equal to Base value at +5pp growth shift
    cfg = _syn_cfg()
    shifted = eval_dcf(cfg, "BASE", dr=0.05)["px"]
    cfg["price"] = shifted
    rd = solve_reverse_dcf(cfg, "BASE")
    assert rd["status"] == "ok" and rd["mode"] == "growth"
    assert abs(rd["implied_dr"] - 0.05) < 1e-3
    assert abs(rd["verify_px"] - shifted) < 0.02

    # Abs mode (fix equity weight so changing cfg['price'] doesn't alter WACC)
    cfg_abs = _syn_cfg(rev_mode="abs", wacc=dict(beta=1.10, beta_note="b", kd_spread=0.015, kd_note="k", we=0.80, we_note="w"))
    cfg_abs["cases"]["BASE"] = case(
        [[1100, 1200, 1300, 1400, 1500], [0.60] * 5, [0.14] * 5, [0.10] * 5, [0.04] * 5, [0.0] * 5,
         [0.05] * 5, [0.03] * 5, [0.08] * 5, 0.21, 0.0, 0.03, 12.0], ["w"] * 13
    )
    target = eval_dcf(cfg_abs, "BASE", dr=0.25)["px"]
    cfg_abs["price"] = target
    rd_abs = solve_reverse_dcf(cfg_abs, "BASE")
    assert rd_abs["status"] == "ok" and rd_abs["mode"] == "abs"
    assert abs(rd_abs["implied_rev_scale"] - 1.25) < 1e-3
    assert abs(rd_abs["verify_px"] - target) < 0.02

    # Abs mode with base_rev == 0
    cfg_z = copy.deepcopy(cfg_abs)
    cfg_z["base"]["rev"] = 0.0
    rd_z = solve_reverse_dcf(cfg_z, "BASE")
    assert rd_z["status"] == "ok_scale" and rd_z["implied_cagr"] is None and rd_z["implied_rev_scale"] is not None

    # Edge cases: at_floor and above_range
    cfg_lo = _syn_cfg(price=0.01)
    assert solve_reverse_dcf(cfg_lo, "BASE")["status"] == "at_floor"
    cfg_hi = _syn_cfg(price=1e7)
    assert solve_reverse_dcf(cfg_hi, "BASE")["status"] == "above_range"


def test_model_risk_flags():
    # Clean: low leverage, healthy FCF, reasonable TV
    q_strong = compute_model_risk(_syn_cfg(
        bridge=[("Cash", 800.0, "c", False), ("Debt", 100.0, "d", True)],
        price=25.0,
    ))
    assert q_strong["flags"] == [] and "grade" not in q_strong

    # Several: high debt + weak interest coverage + unprofitable
    cfg_bad = _syn_cfg(
        bridge=[("Cash", 10.0, "c", False), ("Debt", 5000.0, "d", True)],
        price=10.0,
    )
    cfg_bad["cases"]["BASE"] = case(
        [[-0.05] * 5, [0.30] * 5, [0.20] * 5, [0.15] * 5, [0.05] * 5, [0.0] * 5,
         [0.05] * 5, [0.10] * 5, [0.10] * 5, 0.21, 0.0, 0.01, 6.0], ["w"] * 13
    )
    q_bad = compute_model_risk(cfg_bad)
    assert len(q_bad["flags"]) >= 2

    # Warning flag (e.g. high Bear downside)
    cfg_w = _syn_cfg(bridge=[("Cash", 500.0, "c", False), ("Debt", 100.0, "d", True)], price=200.0)
    q_w = compute_model_risk(cfg_w)
    assert any("Severe Bear" in f for f in q_w["flags"])


def test_margin_swing():
    cfg = _syn_cfg()
    m = margin_swing(cfg)
    base = eval_dcf(cfg)["px"]
    assert m["low"] == round(eval_dcf(cfg, dm=-0.02)["px"] / base - 1, 3) < 0 < m["high"]
    assert m["fragile"] is False and analyze_cfg(cfg)["margin_swing"] == m

    # Thin margins (60% gross less 48% opex): the same 2 points move the value far more
    thin = _syn_cfg()
    thin["cases"]["BASE"]["v"][2] = [0.34] * 5
    t = margin_swing(thin)
    assert t["fragile"] is True and t["high"] > m["high"]

    # Worth nothing at Base, or resting on a wind-down floor: a percentage would mislead
    assert margin_swing(_syn_cfg(bridge=[("Debt", 90000.0, "d", True)])) is None
    assert margin_swing(_syn_cfg(winddown=[("Floor", 50000.0, "n")])) is None


def test_momentum_regimes_and_falling_knife(tmp_path):
    vj = tmp_path / "vj"
    (vj / "logs").mkdir(parents=True)
    # Prior-regime snapshots (30 days apart)
    (vj / "logs" / "watchlist_prerun_2026-11-26.json").write_text(json.dumps({"stocks": [
        {"ticker": "AAA", "bear": 50, "base": 100, "bull": 150, "price_at_model": 90},
        {"ticker": "KNIFE", "bear": 50, "base": 100, "bull": 150, "price_at_model": 100},
    ]}))
    (vj / "logs" / "watchlist_prerun_2026-12-25.json").write_text(json.dumps({"stocks": [
        {"ticker": "AAA", "bear": 55, "base": 110, "bull": 160, "price_at_model": 95},
        {"ticker": "KNIFE", "bear": 40, "base": 80, "bull": 120, "price_at_model": 75},
    ]}))
    (vj / "watchlist.json").write_text(json.dumps({
        "regime": {"name": "bear_caution", "trigger_multiplier": 0.88, "epoch_date": "2026-12-26"},
        "stocks": [
            {"ticker": "AAA", "model_date": "2026-12-26", "bear": 60, "base": 125, "bull": 180, "price_at_model": 95},
            {"ticker": "KNIFE", "model_date": "2026-12-26", "bear": 45, "base": 92, "bull": 140, "price_at_model": 75},
            {"ticker": "NEW", "model_date": "2026-12-26", "bear": 20, "base": 30, "bull": 40, "price_at_model": 25},
        ],
    }))
    m = momentum.all_momentum(str(vj))
    # AAA falls back to prior_regime (100 -> 110 = +10%, NOT 100 -> 125 fake ERP jump!)
    assert m["AAA"]["status"] == "ok" and m["AAA"]["basis"] == "prior_regime"
    assert abs(m["AAA"]["base_chg_pct"] - 0.10) < 1e-4
    assert m["AAA"]["falling_knife"] is False
    # KNIFE detects falling knife
    assert m["KNIFE"]["falling_knife"] is True
    # NEW has < 2 points
    assert m["NEW"]["status"] == "new" and m["NEW"]["base_chg_pct"] is None

    # Once >= 7 days pass in current regime, uses current_regime
    (vj / "logs" / "valuation_history.jsonl").write_text(
        json.dumps({"date": "2026-12-26", "ticker": "AAA", "bear": 60, "base": 125, "bull": 180, "price": 95, "epoch": "2026-12-26"}) + "\n"
        + json.dumps({"date": "2027-01-10", "ticker": "AAA", "bear": 65, "base": 137.5, "bull": 190, "price": 90, "epoch": "2026-12-26"}) + "\n"
    )
    m2 = momentum.all_momentum(str(vj))
    assert m2["AAA"]["basis"] == "current_regime" and abs(m2["AAA"]["base_chg_pct"] - 0.10) < 1e-4


def test_compose_email_regime_and_diagnostics(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "outbox").mkdir()
    today = "2026-12-26"
    (tmp_path / "watchlist.json").write_text(json.dumps({
        "owner_email": "o@example.com",
        "regime": {"name": "bear_caution", "trigger_multiplier": 0.88, "epoch_date": today},
        "stocks": [{"ticker": "AAA", "base": 120.0, "bear": 60.0, "bull": 200.0,
                    "current_trigger": 100.0, "trigger_rule": "base", "price_at_model": 110.0}],
    }))
    (tmp_path / "logs" / f"watchlist_prerun_{today}.json").write_text(json.dumps({"stocks": [
        {"ticker": "AAA", "base": 100.0, "bear": 50.0, "bull": 180.0}
    ]}))
    (tmp_path / "logs" / f"route_{today}.json").write_text(json.dumps({"tickers": {"AAA": {"route": "auto", "why": ["price"]}}}))
    (tmp_path / "logs" / f"auto_{today}.json").write_text(json.dumps({"results": [{
        "ticker": "AAA", "status": "OK", "bear": 60.0, "base": 120.0, "bull": 200.0, "price": 110.0,
        "model_date": today, "model_files": ["x.xlsx"], "source": "auto",
        "diagnostics": {"reverse_dcf": {"status": "ok", "implied_cagr": 0.08, "cagr_gap": -0.02},
                        "quality": {"grade": "Strong", "flags": []},
                        "margin_swing": {"low": -0.31, "high": 0.29, "fragile": True},
                        "cycle": {"years": 9, "normal": 0.22, "model": 0.35, "value_at_normal": 61.5, "high": True}},
    }]}))
    r = subprocess.run([sys.executable, "-I", os.path.join(VJ, "compose_email.py")],
                       capture_output=True, text=True, env=dict(os.environ, VJ_DIR=str(tmp_path), VAL_TODAY=today))
    assert r.returncode == 0
    body = next((tmp_path / "outbox").glob("email_*.txt")).read_text()
    assert "Macro regime: bear_caution (0.88x trigger multiplier)" in body
    assert "mkt-implied 8.0% CAGR (-2.0pp)" in body
    assert "margin -/+2pp: Base -31%/+29% (FRAGILE)" in body
    assert "chip cycle: Base margin 35% vs normal 22%, value at normal 61.50 (HIGH)" in body
    assert "quality Strong (no flags)" in body
