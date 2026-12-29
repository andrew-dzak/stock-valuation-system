import json, os
import pytest
import precheck


def stock(move=0.02, flag=False, hard=None):
    return {"name": "x", "model_date": "2026-11-21", "price": 100.0, "price_at_model": 100.0,
            "move_pct": move, "price_flag": flag, "edgar_hard": hard or [], "edgar_soft": []}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("FORCE_TICKERS", raising=False)
    monkeypatch.setattr(precheck, "PRE", str(tmp_path / "precheck.json"))
    monkeypatch.setattr(precheck, "SCREEN", str(tmp_path / "screen.json"))
    monkeypatch.setattr(precheck, "ROUTE", str(tmp_path / "route.json"))

    def run(stocks, mode="targeted", errors=(), due=(), screen=None):
        json.dump({"date": "2026-11-26", "mode": mode, "errors": list(errors), "stocks": stocks,
                   "second_opinion_due": list(due)}, open(precheck.PRE, "w"))
        if screen is False:
            if os.path.exists(precheck.SCREEN): os.remove(precheck.SCREEN)
        else:
            json.dump({"stocks": screen or [{"ticker": t, "flag": "none"} for t in stocks]}, open(precheck.SCREEN, "w"))
        r = precheck.route()
        assert r == json.load(open(precheck.ROUTE))
        return r
    return run


def base():
    return {"TKA": stock(), "TKB": stock(), "TKC": stock(), "TKD": stock(), "TKE": stock(), "TKF": stock(), "TKG": dict(stock(), standalone=True, screen_skip=True)}


def test_price_move_cfg_stock_is_auto(env):
    s = base(); s["TKA"] = stock(-0.178, True)
    r = env(s)
    assert r["tickers"]["TKA"]["route"] == "auto"
    assert r["tickers"]["TKE"]["route"] == "skip"
    assert r["opus"] == []


def test_price_move_standalone_is_helper(env):
    s = base(); s["TKG"] = dict(stock(-0.24, True), standalone=True)
    assert env(s)["tickers"]["TKG"]["route"] == "helper"
    s2 = base(); s2["TKB"] = stock(-0.24, True); s2["TKF"] = stock(0.18, True); s2["TKH"] = stock(-0.20, True)
    r = env(s2)
    assert r["tickers"]["TKB"]["route"] == "auto"
    assert r["tickers"]["TKF"]["route"] == "auto"
    assert r["tickers"]["TKH"]["route"] == "auto"


def test_hard_filing_is_opus(env):
    s = base(); s["TKC"] = stock(hard=[{"form": "10-Q", "date": "2026-11-21", "items": ""}])
    r = env(s)
    assert r["tickers"]["TKC"]["route"] == "opus" and r["opus"] == ["TKC"]


def test_screen_possible_is_opus(env):
    sc = [{"ticker": t, "flag": "none"} for t in base()]
    sc[3] = {"ticker": "TKD", "flag": "possible", "event": "guidance cut"}
    r = env(base(), screen=sc)
    assert r["tickers"]["TKD"]["route"] == "opus" and r["opus"] == ["TKD"]


def test_second_opinion_alone_does_not_wake(env):
    r = env(base(), due=["TKE", "TKD"])
    assert r["opus"] == [] and r["second_opinion"] == "TKE"
    assert r["tickers"]["TKE"]["route"] == "skip"


def test_full_mode_routes_all_to_opus(env):
    r = env(base(), mode="full", screen=False)
    assert all(v["route"] == "opus" for v in r["tickers"].values())
    assert sorted(r["opus"]) == sorted(base())


def test_price_unavailable_is_opus(env):
    s = base(); s["TKA"] = {"name": "x", "model_date": "2026-11-21", "price_flag": None}
    r = env(s, errors=["TKA price: HTTP 404"])
    assert r["tickers"]["TKA"]["route"] == "opus"
    assert "price unavailable" in r["tickers"]["TKA"]["why"]
    assert r["opus"] == ["TKA"]


def test_force_tickers(env, monkeypatch):
    monkeypatch.setenv("FORCE_TICKERS", "TKF")
    r = env(base())
    assert r["tickers"]["TKF"]["route"] == "opus" and r["opus"] == ["TKF"]


def test_global_error_and_missing_screen_fail_safe(env):
    r = env(base(), errors=["EDGAR ticker map: timeout"])
    assert sorted(r["opus"]) == sorted(base())
    r = env(base(), screen=False)
    assert sorted(r["opus"]) == sorted(k for k in base() if k != "TKG")  # TKG is never screened


def test_news_flag_dated_before_or_on_model_date_is_ignored(env, monkeypatch, tmp_path):
    wl = tmp_path / "wl.json"; json.dump({"stocks": []}, open(wl, "w"))
    monkeypatch.setattr(precheck, "WL", str(wl))  # not the live watchlist, whose news_judged entries change daily
    sc = [{"ticker": t, "flag": "none"} for t in base()]
    sc[2] = {"ticker": "TKC", "flag": "likely", "event": "Q1 results", "date": "2026-11-19"}   # model_date 2026-11-21
    sc[3] = {"ticker": "TKD", "flag": "possible", "event": "buyback", "date": "2026-11-21"}   # same day
    sc[0] = {"ticker": "TKA", "flag": "possible", "event": "8-K", "date": "2026-11-23"}        # after -> opus
    sc[1] = {"ticker": "TKB", "flag": "possible", "event": "rumour", "date": ""}               # undated -> opus
    r = env(base(), screen=sc)
    assert r["tickers"]["TKC"]["route"] == "skip" and r["tickers"]["TKD"]["route"] == "skip"
    assert sorted(r["opus"]) == ["TKA", "TKB"]


def test_news_already_judged_is_ignored(env, monkeypatch, tmp_path):
    wl = tmp_path / "wl.json"
    json.dump({"stocks": [{"ticker": "TKL", "news_judged": [{"date": "2026-11-09", "event": "notes", "verdict": "not material"}]}]},
              open(wl, "w"))
    monkeypatch.setattr(precheck, "WL", str(wl))
    s = base(); s["TKL"] = dict(stock(), model_date="2026-11-05")
    sc = [{"ticker": t, "flag": "none"} for t in s]
    sc[-1] = {"ticker": "TKL", "flag": "likely", "event": "bond issue", "date": "2026-11-09"}
    r = env(s, screen=sc)
    assert r["tickers"]["TKL"]["route"] == "skip"
    sc[-1] = dict(sc[-1], date="2026-11-24")   # a NEW event on another date still wakes Opus
    assert env(s, screen=sc)["tickers"]["TKL"]["route"] == "opus"


def test_news_judged_matches_within_3_days(env, monkeypatch, tmp_path):
    """The screener dated the same TKL bond deal 11-09 on one day and 11-10 the next."""
    wl = tmp_path / "wl.json"
    json.dump({"stocks": [{"ticker": "TKL", "news_judged": [{"date": "2026-11-09", "event": "notes", "verdict": "not material"}]}]},
              open(wl, "w"))
    monkeypatch.setattr(precheck, "WL", str(wl))
    s = base(); s["TKL"] = dict(stock(), model_date="2026-11-05")
    sc = [{"ticker": t, "flag": "none"} for t in s]
    for d, want in (("2026-11-10", "skip"), ("2026-11-12", "skip"), ("2026-11-06", "skip"), ("2026-11-13", "opus")):
        sc[-1] = {"ticker": "TKL", "flag": "likely", "event": "bond issue", "date": d}
        assert env(s, screen=sc)["tickers"]["TKL"]["route"] == want, d


def test_exchange_rate_move_is_auto(env):
    s = base(); s["TKM"] = dict(stock(), fx_flag=True, fx_move_pct=-0.017)
    r = env(s)
    assert r["tickers"]["TKM"] == {"route": "auto", "why": ["exchange rate -1.7%"]} and r["opus"] == []


def test_exchange_rate_error_does_not_wake_opus(env):
    s = base(); s["TKN"] = dict(stock(), fx_error="timeout")
    r = env(s)
    assert r["tickers"]["TKN"]["route"] == "skip" and r["opus"] == []


def test_check_flags_rate_moves_above_one_percent(env, monkeypatch):
    wl = {"owner_email": "x@example.com", "last_full_refresh": "2026-12-01", "stocks": [
        {"ticker": t, "name": t, "yahoo": t, "model_date": "2026-12-01", "price_at_model": 10.0,
         "second_opinion": {"date": "2026-12-01"},
         "extra_inputs": {"TKN": {"fx": "EURUSD=X"}, "TKM": {"fx": "GBPUSD=X"}}.get(t, {})} for t in ("TKN", "TKM", "TKI")]}
    monkeypatch.setattr(precheck, "TODAY", "2026-12-10")
    monkeypatch.setattr(precheck, "load", lambda: wl)
    monkeypatch.setattr(precheck, "get", lambda *a: {})
    monkeypatch.setattr(precheck, "model_fx", lambda t: 1.0)
    monkeypatch.setattr(precheck, "yahoo_close", lambda s: {"EURUSD=X": 1.009, "GBPUSD=X": 0.985}.get(s, 10.0))
    precheck.check()
    r = json.load(open(precheck.PRE))["stocks"]
    assert r["TKN"]["fx_flag"] is False and r["TKM"]["fx_flag"] is True and "fx_flag" not in r["TKI"]
