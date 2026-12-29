import json, os, sys
import pytest
VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(VJ, "crosscheck"))
import run_crosscheck as rc


def test_net_debt_and_rate_come_from_the_model():
    cfg = {"sync_with_model": {"model": "x", "fx_rate": 1.25, "converted": [["ddm", "d0"]]}, "market": {},
           "cost_of_equity": {}, "ddm": {"d0": 1.0, "d0_src": "s."}}
    model = {"bridge": [("Cash (9/30/26)", 50, "", False), ("Pension asset", 5, "", False), ("Minorities", -20, "", False), ("Debt", 80, "", True)]}
    out = rc.sync_with_model(cfg, model, 0.05, 1.5)
    assert (out["market"]["net_debt"], out["market"]["other_deductions"]) == (30, 15)
    assert out["cost_of_equity"]["rf"] == 0.05 and out["ddm"]["d0"] == 1.2


def test_configs_without_the_option_are_untouched():
    assert rc.sync_with_model({"market": {"net_debt": 1}}, None, None) == {"market": {"net_debt": 1}}
