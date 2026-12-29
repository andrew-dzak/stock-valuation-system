import json, os, sys
import pytest
VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, VJ)
import model_checks as mc
from providers.base import Statement

EST = "Est. Q4-2026 free cash flow"
CONF = {"lines": {EST: {"kind": "bridge", "from": "2026-09-30", "to": "2026-12-31"}}}


def bridge(date="9/30/26", est=True):
    b = [(f"Cash and cash equivalents ({date})", 100.0, "", False), (f"Debt ({date})", 40.0, "", True)]
    return b + ([(EST, 25.0, "", False)] if est else [])


def quarter(end, cash=100e6, debt=40e6, rev=50e6, cur="USD"):
    return Statement(end=end, period="quarterly", currency=cur, source="x", values={"cash": cash, "debt": debt, "revenue": rev})


QS = [quarter(e) for e in ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")]


def kinds(w):
    return [k for k, _ in w]


def test_quiet_while_the_estimate_is_needed():
    assert mc.check_lines(bridge(), CONF, "2027-01-20", "2026-09-30") == []


def test_balance_sheet_rolled_but_estimate_left_in():
    w = mc.check_lines(bridge("12/31/26"), CONF, "2027-02-20", "2026-12-31")
    assert kinds(w) == ["double count"] and "remove it" in w[0][1]


def test_partly_covered():
    conf = {"lines": {EST: {"kind": "bridge", "from": "2026-09-30", "to": "2027-06-30"}}}
    w = mc.check_lines(bridge("12/31/26"), conf, "2027-02-20", "2026-12-31")
    assert kinds(w) == ["double count"] and "only the part after" in w[0][1]


def test_quiet_after_line_removed():
    assert mc.check_lines(bridge("12/31/26", est=False), CONF, "2027-02-20", "2026-12-31") == []


def test_newer_accounts_published():
    assert kinds(mc.check_lines(bridge(), CONF, "2027-02-20", "2026-12-31")) == ["newer accounts"]


def test_no_data_source_falls_back_to_the_calendar():
    assert mc.check_lines(bridge(), CONF, "2027-02-20", None) == []
    assert kinds(mc.check_lines(bridge(), CONF, "2027-03-20", None)) == ["newer accounts"]


def test_year_end_balance_sheet_is_kept_on_purpose():
    """Newer quarters must not trigger a roll, but rolling with the line left in must."""
    conf = {"lines": {EST: {"kind": "after year end", "from": "2026-09-30", "to": "2026-12-31"}}}
    assert mc.check_lines(bridge(), conf, "2027-05-01", "2027-03-31") == []
    assert kinds(mc.check_lines(bridge("9/30/27"), conf, "2027-11-01", "2027-09-30")) == ["double count"]


@pytest.mark.parametrize("label", ["Est. Q1 FY28 FCF", "Buybacks Jan-Mar 2027", "Dividend paid Feb 2027"])
def test_new_temporary_line_must_be_listed(label):
    b = bridge(est=False) + [(label, 5.0, "", False)]
    assert kinds(mc.check_lines(b, {}, "2027-01-01")) == ["unlisted"]
    assert mc.check_lines(b, {"not_temporary": [label]}, "2027-01-01") == []


@pytest.mark.parametrize("label", ["Customer prepayments (Apple)", "Noncontrolling interests at fair value (est.)"])
def test_lasting_lines_are_not_temporary(label):
    assert mc.check_lines(bridge(est=False) + [(label, -5.0, "", False)], {}, "2027-01-01") == []


def test_undated_label_counts_until_its_figure_changes():
    conf = dict(CONF, undated={"line": "Cash", "value": 100.0, "date": "2026-09-30"})
    b = [("Cash", 100.0, "", False), (EST, 25.0, "", False)]
    assert mc.check_lines(b, conf, "2027-01-01", "2026-09-30") == []
    b[0] = ("Cash", 130.0, "", False)
    assert kinds(mc.check_lines(b, conf, "2027-01-01", "2026-09-30")) == ["balance date"]


def test_label_dates():
    assert mc.label_date("Cash (30 Sep 2026)") == mc.label_date("Cash (9/30/26)") == "2026-09-30"
    assert mc.label_date("Cash") is None


CFG = {"bridge": bridge(), "target_ltm": {"rev": 200.0}}


def test_figures_agree():
    assert mc.check_figures(CFG, CONF, QS) == ([], [])


@pytest.mark.parametrize("field,value,kind", [("cash", 120e6, "cash"), ("debt", 60e6, "debt"), ("revenue", 90e6, "revenue")])
def test_figures_differ(field, value, kind):
    q = QS[:3] + [quarter("2026-09-30", **{{"revenue": "rev"}.get(field, field): value})]
    assert kinds(mc.check_figures(CFG, CONF, q)[0]) == [kind]


def test_known_difference_is_quiet_until_it_changes():
    conf = dict(CONF, accepted={"debt": {"gap": -60, "why": "converts apart"}})
    assert mc.check_figures(CFG, conf, QS[:3] + [quarter("2026-09-30", debt=100e6)])[0] == []
    w = mc.check_figures(CFG, conf, QS[:3] + [quarter("2026-09-30", debt=140e6)])[0]
    assert kinds(w) == ["debt"] and "converts apart" in w[0][1]


def test_other_period_or_missing_is_reported_not_guessed():
    assert mc.check_figures(CFG, CONF, QS[:3]) == ([], ["cash", "debt", "revenue"])
    w, miss = mc.check_figures(CFG, CONF, QS[:3] + [quarter("2026-09-30", debt=None)])
    assert (w, miss) == ([], ["debt"])


def test_foreign_currency_and_scale():
    euro = [quarter(q.end, cur="EUR") for q in QS]
    cfg = {"bridge": [(a, v * 1.1, n, d) for a, v, n, d in bridge()], "target_ltm": {"rev": 220.0}}
    assert mc.check_figures(cfg, CONF, euro, fx=1.1)[0] == []
    bn = {"bridge": [(a, v / 1000, n, d) for a, v, n, d in bridge()], "target_ltm": {"rev": 0.2}}
    assert mc.check_figures(bn, dict(CONF, scale=1000), QS)[0] == []


def test_run_marks_only_new_warnings_and_survives_errors():
    models = {"A": ({"bridge": bridge("12/31/26"), "target_ltm": {}}, None), "B": (CFG, None)}

    def load(t):
        if t == "C":
            raise SyntaxError("broken")
        return models.get(t)
    get = lambda ts: {t: ([], f"{t}: timeout") for t in ts}
    one = mc.run(["A", "B", "C", "TKG"], {"A": CONF, "B": CONF}, get, load, "2027-01-20")
    assert [(w["ticker"], w["new"]) for w in one["warnings"]] == [("A", True)]
    assert len(one["errors"]) == 3
    seen = {(w["ticker"], w["text"]) for w in one["warnings"]}
    assert not mc.run(["A"], {"A": CONF}, get, load, "2027-01-21", seen)["warnings"][0]["new"]


def test_real_models_have_every_temporary_line_listed():
    """Offline: settings and models agree, and each listed line starts at the balance sheet the model uses."""
    conf = json.load(open(os.path.join(VJ, "model_checks.json")))
    for s in json.load(open(os.path.join(VJ, "watchlist.json")))["stocks"]:
        m = mc.load_model(s["ticker"])
        if not m:
            continue
        c = conf.get(s["ticker"], {})
        assert set(c.get("lines", {})) <= {b[0] for b in m[0]["bridge"]}, s["ticker"]
        assert [w for w in mc.check_lines(m[0]["bridge"], c, mc.today()) if w[0] in ("unlisted", "balance date")] == [], s["ticker"]
