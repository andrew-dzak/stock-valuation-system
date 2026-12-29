"""Automated hygiene checks across all active dcf_engine configs in watchlist.json."""
import importlib
import json
import os
import re
import sys

import pytest

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(VJ, "builders"))
from cfg_common import RF_USD  # noqa: E402

NON_DEBT_KEYWORDS = (
    "minority", "noncontrolling", "non-controlling",
    "advances", "prepayment", "deferred", "est.", "post-employment",
    "operating lease liabilities",
)


def _watchlist_stocks():
    p = os.path.join(VJ, "watchlist.json")
    stocks = json.load(open(p))["stocks"] if os.path.exists(p) else []
    return [{"ticker": "DEMO"}] + [s for s in stocks if not s.get("standalone")]


@pytest.mark.parametrize("stock", _watchlist_stocks(), ids=lambda s: s["ticker"])
def test_config_hygiene(stock):
    tk = stock["ticker"]
    cfg_path = os.path.join(VJ, "builders", f"cfg_{tk.lower()}.py")
    assert os.path.exists(cfg_path), f"Missing config {cfg_path}"
    src = open(cfg_path).read()
    assert re.search(rf'auto\("{re.escape(tk)}",\s*"price"', src), f"{tk}: price must use auto(...)"

    cfg = importlib.import_module(f"cfg_{tk.lower()}").CFG
    w = cfg["wacc"]
    rf = cfg.get("rf", RF_USD)

    # 1. Dynamic credit spread required (no static kd)
    assert "kd_spread" in w and w["kd_spread"] is not None, f"{tk}: must use wacc['kd_spread']"
    assert "kd" not in w, f"{tk}: remove static wacc['kd'] once kd_spread is set"
    kd = rf + w["kd_spread"]
    assert kd >= rf, f"{tk}: kd ({kd:.4f}) < rf ({rf:.4f})"

    # 2. High leverage requires fixed target equity weight
    fd = cfg["shares"] + sum(v for _, v, _ in cfg["dilution"])
    eq_mv = cfg["price"] * fd
    debt = sum(v for _, v, _, is_debt in cfg["bridge"] if is_debt)
    d_v = debt / (eq_mv + debt) if (eq_mv + debt) > 0 else 0.0
    if d_v > 0.25:
        assert w.get("we") is not None, f"{tk}: D/V={d_v:.1%} > 25% requires explicit wacc['we']"

    # 3. Non-debt liabilities / estimates must not be flagged is_debt=True
    for lab, _, _, is_debt in cfg["bridge"]:
        if is_debt:
            low = lab.lower()
            bad = [kw for kw in NON_DEBT_KEYWORDS if kw in low]
            assert not bad, f"{tk}: bridge line {lab!r} has {bad} marked is_debt=True"

    # 4. Contingent claims must be sorted ascending by strike
    if cfg.get("claims"):
        strikes = [c[2] for c in cfg["claims"]]
        assert strikes == sorted(strikes), f"{tk}: claims strikes not sorted: {strikes}"

    # 5. No Est. FCF/burn bridge line when bs_date is set (prevents double-counting)
    if cfg.get("bs_date"):
        for lab, _, _, _ in cfg["bridge"]:
            assert not re.search(r"\best\.\s*(q[1-4]|h[12]|fcf|cash)", lab.lower()), (
                f"{tk}: bs_date set but estimated FCF bridge line remains: {lab!r}"
            )

    # 6. No double-counted Bear/Bull WACC premia (uniform across cases)
    prems = [cfg["cases"][c]["v"][10] for c in ("BEAR", "BASE", "BULL")]
    assert prems[0] == prems[1] == prems[2], f"{tk}: Bear/Base/Bull WACC premia must be uniform (got {prems})"


def test_crosscheck_erp_matches_the_dcf():
    import glob
    import cfg_common
    for p in glob.glob(os.path.join(VJ, "crosscheck", "configs", "*.json")):
        assert json.load(open(p))["cost_of_equity"]["erp"] == cfg_common.ERP, p


def test_job_instructions_state_the_live_erp():
    import cfg_common
    assert f"ERP is **{cfg_common.ERP * 100:.1f}%**" in open(os.path.join(VJ, "JOB.md")).read()
