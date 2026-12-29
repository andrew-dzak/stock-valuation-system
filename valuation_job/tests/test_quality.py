"""The quality grade comes from reported results, and missing data never earns a Strong."""
import inspect, json, os, sys

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, VJ)
import fundamentals, quality  # noqa: E402
from quality import grade  # noqa: E402


def yrs(**last):
    y = [dict(end=f"{2022 + i}-12-31", rev=100 + 5 * i, op=20 + i, ebitda=25 + i, fcf=15, sbc=2, interest=1, debt=30,
              cash=10, ic=100, tax=0.25, shares=100) for i in range(4)]
    y[-1].update(last)
    return y


def test_strong_and_each_flag():
    assert grade(yrs()) == grade(yrs()) | {"grade": "Strong", "flags": [], "not_checked": []}
    for change, word, g in [(dict(op=-1), "Operating loss", "Caution"), (dict(interest=10), "interest cover", "Caution"),
                            (dict(ebitda=-1), "no EBITDA", "Caution"), (dict(debt=200), "High debt", "Watch"),
                            (dict(rev=90), "Sales shrinking", "Watch"), (dict(op=12), "Margin fell", "Watch"),
                            (dict(shares=120), "Share count", "Watch")]:
        r = grade(yrs(**change))
        assert r["grade"] == g and any(word in f for f in r["flags"]), (change, r)


def test_cash_burn_counts_stock_pay_and_low_roic():
    y = yrs()
    for q in y[-2:]:
        q["sbc"] = 16
    assert grade(y)["flags"] == ["Burned cash in 2 of 3 years"]
    y = [dict(q, ic=1000) for q in yrs()]
    assert grade(y)["flags"][0].startswith("Low return on capital")


def test_missing_data_is_never_strong():
    assert grade(None)["grade"] == grade(yrs()[:2])["grade"] == "Unrated"
    y = yrs()
    del y[-1]["debt"]
    assert grade(y)["grade"] == "Watch" and "leverage" in grade(y)["flags"][0]
    assert "stock pay in cash flow" in grade([{k: v for k, v in q.items() if k != "sbc"} for q in yrs()])["not_checked"]


def test_no_revenue_company_does_not_crash():
    assert grade([dict(q, rev=0, op=-5, ebitda=-5) for q in yrs()])["grade"] == "Caution"


def test_parse_drops_incomplete_years():
    row = lambda k, *v: {"meta": {"type": ["annual" + k]}, "annual" + k: [{"asOfDate": d, "reportedValue": {"raw": x}} for d, x in v]}
    got = fundamentals.parse([row("OperatingRevenue", ("2024-12-31", 9), ("2025-12-31", 10)), row("FreeCashFlow", ("2025-12-31", 1)),
                              row("OperatingIncome", ("2024-12-31", 2), ("2025-12-31", 3))])
    assert got == [{"end": "2025-12-31", "rev": 10, "fcf": 1, "op": 3}]


def test_saved_grades_match_reported_results():
    fin = json.load(open(os.path.join(VJ, "fundamentals.json")))
    for s in json.load(open(os.path.join(VJ, "watchlist.json")))["stocks"]:
        if s["ticker"] in fin:
            assert s["diagnostics"]["quality"] == grade(fin[s["ticker"]]["years"]), s["ticker"]


def test_grade_uses_no_model_input():
    assert "cfg" not in inspect.getsource(quality)
