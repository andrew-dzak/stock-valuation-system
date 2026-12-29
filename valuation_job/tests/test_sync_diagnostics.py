"""Diagnostics stay in step with the model whoever refreshed it, and momentum leaves out model edits."""
import copy, os, sys

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [VJ, os.path.join(VJ, "builders"), os.path.join(VJ, "tests")]
import momentum  # noqa: E402
from diagnostics import eval_dcf, method_id  # noqa: E402
from sync_diagnostics import sync  # noqa: E402
from test_top3_upgrades import _syn_cfg  # noqa: E402


def saved(cfg, **kw):
    v = {c.lower(): round(eval_dcf(cfg, c)["px"], 2) for c in ("BEAR", "BASE", "BULL")}
    return {"ticker": "TST", "model_date": "2026-12-26", "price_at_model": cfg["price"], **v, **kw}


def test_sync_replaces_old_diagnostics_and_logs_once():
    cfg = _syn_cfg()
    wl = {"stocks": [saved(cfg, diagnostics={"quality": {"grade": "OLD"}}, diagnostics_stale={"reason": "x"})]}
    rows, stale = sync(wl, lambda t: cfg, {}, "2026-12-28")
    s = wl["stocks"][0]
    assert not stale and "diagnostics_stale" not in s and s["diagnostics"]["quality"]["grade"] != "OLD"
    assert rows[0]["method"] == method_id(cfg) and rows[0]["date"] == "2026-12-26"
    assert sync(wl, lambda t: cfg, {"TST": rows[0]}, "2026-12-28")[0] == []


def test_sync_marks_mismatch_and_errors_stale():
    cfg = _syn_cfg()
    for bad in (dict(base=1.0), dict(price_at_model=80.0)):
        wl = {"stocks": [saved(cfg, diagnostics={"keep": 1}) | bad]}
        rows, stale = sync(wl, lambda t: cfg, {}, "2026-12-28")
        assert rows == [] and "TST" in stale and wl["stocks"][0]["diagnostics"]["keep"] == 1
    assert "ValueError" in sync({"stocks": [saved(cfg)]}, lambda t: float("x"), {}, "d")[1]["TST"]


def test_method_id_ignores_forecast_but_sees_method():
    a = _syn_cfg()
    b = copy.deepcopy(a)
    b["price"] = 70.0
    b["cases"]["BASE"]["v"][0] = [0.01] * 5
    b["cases"]["BASE"]["v"][11] = 0.015  # terminal growth
    b["cases"]["BASE"]["v"][12] += 1     # exit multiple
    b["wacc"]["beta"] = 1.40
    assert method_id(a) == method_id(b)

    for mutate in (
        lambda c: c.__setitem__("erp", 0.065),
        lambda c: c.__setitem__("term_norm", {"mode": "capex", "norm_nwc": True}),
        lambda c: c["wacc"].__setitem__("we", 0.80),
        lambda c: c["cases"]["BASE"]["v"].__setitem__(10, 0.01),
    ):
        c = copy.deepcopy(a)
        mutate(c)
        assert method_id(a) != method_id(c)


def P(d, base, method=None, price=100):
    return {"date": d, "base": base, "price": price, "epoch": "e", "method": method}


def test_momentum_leaves_out_method_change_even_past_unfingerprinted_points():
    pts = [P("2027-01-01", 100, "a"), P("2027-01-10", 110), P("2027-01-20", 55, "b"), P("2027-01-30", 66, "b")]
    m = momentum.compute_momentum("T", pts, {}, "e")
    assert m["base_chg_pct"] == 0.32 and m["raw_base_chg_pct"] == -0.34 and m["model_edits_excluded"] == 1


def test_momentum_leaves_out_listed_edits_and_only_them():
    pts = [P("2026-12-15", 100), P("2026-12-16", 100), P("2026-12-17", 50, price=80), P("2026-12-18", 40, price=80)]
    m = momentum.compute_momentum("T", pts, {}, "e", edits=["2026-12-16"])
    assert m["status"] == "new"  # under 7 days in the current regime
    m = momentum.compute_momentum("T", [dict(p, epoch="old") for p in pts], {}, "e", edits=["2026-12-16"])
    assert m["base_chg_pct"] == -0.2 and m["falling_knife"] is True
