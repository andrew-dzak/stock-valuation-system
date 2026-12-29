import datetime as dt, os, sys
import pytest
VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, VJ)
import forecast_checks as fc

DAY = "2026-12-27"
STOCK = {"ticker": "AAA", "yahoo": "AAA", "currency": "USD"}
DEC = dt.date(2026, 12, 31)


def row(period="0y", end="2026-12-31", sales=110e6, ago=100e6, eps=1.0, eps30=1.0, n=10, cur="USD"):
    return {"period": period, "end": end, "currency": cur, "sales": sales, "low": sales, "high": sales, "n": n,
            "year_ago": ago, "eps": eps, "eps_n": n, "eps_currency": "USD", "eps_30d": eps30}


def model(sales=(100, 110, 120, 130), end=DEC, fx=None):
    return {"base_end": end, "sales": list(sales), "fx": fx}


def go(rows, m=None, history=(), state=None, day=DAY, stock=STOCK, fx=lambda p: 1.0, **kw):
    return fc.run([stock], list(history), {} if state is None else state, day=day, get=lambda s: ({"AAA": rows}, {}),
                  load=lambda s: m or model(), fx=fx, **kw)


# ---- matching years ----
def test_normal_years():
    rows = [row(), row("+1y", "2027-12-31", 121e6, 110e6)]
    assert fc.place(rows, [100e6, 110e6, 120e6], DEC) == [1, 2]


def test_label_one_year_behind():
    s = [32000, 50000, 82500, 97500]
    rows = [row(end="2026-10-31", sales=84000, ago=50000), row("+1y", "2027-10-31", 140000, 84000)]
    assert fc.place(rows, s, dt.date(2026, 11, 1)) == [2, 3]


def test_label_one_year_ahead():
    s = [11900, 13300, 14000, 14250]
    rows = [row(end="2027-11-30", sales=13300, ago=11900), row("+1y", "2028-11-30", 14700, 14000)]
    assert fc.place(rows, s, dt.date(2026, 11, 27)) == [1, 3]


def test_finished_year_still_shown_gives_way_to_the_current_one():
    """Just after annual results: the first row holds the finished year's sales beside the next year's profit per share."""
    m = model((11900, 13300, 12200, 13500), dt.date(2026, 11, 27))
    out, rows = go([row(end="2027-11-30", sales=13300e6, ago=11900e6, eps=7.0, eps30=6.0),
                    row("+1y", "2028-11-30", 14700e6, 14000e6, eps=8.0, eps30=8.0)], m)
    assert [(r["year_end"], r["sales"], r["eps"]) for r in rows] == [("2027-11-27", 14000e6, None), ("2028-11-27", 14700e6, 8.0)]
    assert [(w["kind"], w["year_end"]) for w in out["warnings"]] == [("sales gap", "2027-11-27")] and not out["errors"]


def test_january_year_end():
    rows = [row(end="2027-01-31", sales=7698, ago=7683), row("+1y", "2028-01-31", 7888, 7698)]
    assert fc.place(rows, [7683, 7650, 7688], dt.date(2027, 1, 30)) == [1, 2]


def test_no_year_ago_figure_uses_label():
    assert fc.place([row(ago=None)], [None, 110, 120], DEC) == [1]


def test_year_that_fits_nowhere_is_reported_not_guessed():
    out, rows = go([row(ago=500e6)])
    assert not out["warnings"] and not rows and "could not be matched" in out["errors"][0]


# ---- sales gap ----
def big():
    return [row(), row("+1y", "2027-12-31", 200e6, 110e6)]


def test_gap_is_new_once():
    state = {}
    first, _ = go(big(), state=state)
    assert [(w["kind"], w["new"], w["gap"]) for w in first["warnings"]] == [("sales gap", True, -0.4)]
    assert "year to Dec 2027" in first["warnings"][0]["text"] and "-40%" in first["warnings"][0]["text"]
    assert go(big(), state=state)[0]["warnings"][0]["new"]  # a second run on the same day keeps it
    assert not go(big(), state=state, day="2026-12-28")[0]["warnings"][0]["new"]


def test_gap_new_again_when_much_larger():
    state = {"AAA 2027-12-31 gap": {"value": -0.25, "date": "2026-12-01"}}
    assert go(big(), state=state)[0]["warnings"][0]["new"]


def test_gap_hovering_at_the_limit_is_not_new_again():
    state = {"AAA 2027-12-31 gap": {"value": -0.11, "date": "2026-12-01"}}
    out, _ = go([row(), row("+1y", "2027-12-31", 132e6, 110e6)], state=state)  # -9%
    assert not out["warnings"][0]["new"] and state
    out, _ = go([row(), row("+1y", "2027-12-31", 125e6, 110e6)], state=state)  # -4%
    assert not out["warnings"] and not state


def test_few_analysts_and_zero_sales_give_no_gap():
    assert not go([row(), row("+1y", "2027-12-31", 200e6, 110e6, n=2)])[0]["warnings"]
    assert not go([row(sales=0, ago=0)], model((None, 0, 15)))[0]["warnings"]


def test_currency_rate_from_model_then_market():
    s = {**STOCK, "currency": "USD"}
    def boom(p): raise AssertionError("must use the model's rate")
    assert not go([row(sales=100e6, ago=None, cur="EUR")], model(fx=1.1), stock=s, fx=boom)[0]["warnings"]
    seen = []
    out, _ = go([row(sales=10e9, ago=None, cur="INR")], stock=s, fx=lambda p: seen.append(p) or 0.011)
    assert not out["warnings"] and seen == ["INRUSD"]


def test_scale():
    rows = [row(sales=110e9, ago=100e9)]
    out, keep = go(rows, scales={"AAA": 1000})
    assert not out["warnings"] and not out["errors"] and len(keep) == 1
    assert go(rows)[0]["errors"]  # without the scale nothing fits


# ---- forecast changes ----
def saved(date, sales, year="2026-12-31"):
    return {"date": date, "ticker": "AAA", "year_end": year, "currency": "USD", "sales": sales, "low": 0, "high": 0,
            "n": 9, "eps": 1.0, "eps_n": 9, "eps_currency": "USD"}


def test_sales_cut_against_a_month_ago():
    h = [saved("2026-11-01", 150e6), saved("2026-11-20", 118e6), saved("2026-12-20", 110e6)]
    w = go([row()], history=h)[0]["warnings"]
    assert [x["kind"] for x in w] == ["forecast change"] and "cut -7%" in w[0]["text"]


def test_small_sales_change_is_quiet():
    assert not go([row()], history=[saved("2026-11-20", 112e6)])[0]["warnings"]


def test_other_fiscal_year_is_not_compared():
    assert not go([row()], history=[saved("2026-11-20", 60e6, "2025-12-31")])[0]["warnings"]


def test_profit_change_and_sign():
    w = go([row(eps=-1.2, eps30=-1.0)])[0]["warnings"]
    assert "profit per share forecast cut -20%" in w[0]["text"]
    assert not go([row(eps=0.02, eps30=0.05)])[0]["warnings"]


# ---- saving and errors ----
def test_saved_only_when_changed():
    rows = go([row()])[1]
    assert len(rows) == 1 and rows[0]["year_end"] == "2026-12-31"
    assert go([row()], history=rows, day="2026-12-28")[1] == []
    assert len(go([row(sales=111e6)], history=rows, day="2026-12-28")[1]) == 1


def test_yahoo_down_gives_one_line_and_keeps_state():
    state = {"AAA 2027-12-31 gap": {"value": -0.4, "date": "2026-12-01"}}
    out, rows = fc.run([STOCK, {**STOCK, "ticker": "BBB"}], [], state, day=DAY, get=lambda s: ({}, dict.fromkeys(s, "timeout")),
                       load=lambda s: model())
    assert len(out["errors"]) == 1 and "all stocks" in out["errors"][0] and state and not rows


def test_bad_stock_does_not_stop_the_others():
    def load(s):
        if s["ticker"] == "BBB": raise OSError("gone")
        return model()
    out, rows = fc.run([{**STOCK, "ticker": "BBB"}, STOCK], [], {}, day=DAY, get=lambda s: ({"AAA": [row()]}, {}), load=load)
    assert len(rows) == 1 and out["errors"][0].startswith("BBB")


def test_parse():
    r = {"earningsTrend": {"trend": [
        {"period": "+1y", "endDate": "2027-12-31", "revenueEstimate": {"avg": {"raw": 5}, "revenueCurrency": "USD"}, "earningsEstimate": {}},
        {"period": "0q", "endDate": "2026-12-31"}, {"period": "0y", "endDate": "2026-12-31", "revenueEstimate": {}, "epsTrend": {"30daysAgo": {"raw": 2}}}]}}
    got = fc.parse(r)
    assert [g["period"] for g in got] == ["0y", "+1y"] and got[1]["sales"] == 5 and got[0]["eps_30d"] == 2
    assert fc.parse({}) == []
