import json, os
import pytest
import apply_results as ar

REAL_WL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "watchlist.json")


def S(kind, **kw):
    return {"trigger_calc": dict(kind=kind, **kw)}


def test_mult_rounds_down():
    assert ar.new_trigger(S("mult", of="bull", k=0.5, step=0.05, mode="down"), 0, 0, 8.18) == 4.05
    assert ar.new_trigger(S("mult", of="base", k=0.85, step=0.25, mode="down"), 40, 101, 160) == 85.75


def test_prob():
    st = S("prob", w=[0.25, 0.5, 0.25], step=0.05, mode="down")
    assert ar.new_trigger(st, 1.0, 2.0, 6.1) == 2.75


def test_nearest():
    assert ar.new_trigger(S("mult", of="base", k=0.7, step=0.5, mode="nearest"), 50, 80.5, 120) == 56.5


def test_mid_fixed():
    assert ar.new_trigger(S("mid_fixed", fixed=120.6, step=0.25, mode="down"), 80, 150, 220) == 100.25


def test_owner_fixed_none():
    assert ar.new_trigger(S("owner_fixed"), 50, 100, 150) is None


def test_float_safe_floor():
    # 0.85*100 = 85.0 exactly representable trouble: 0.29*100 style
    st = S("mult", of="base", k=0.29, step=0.01, mode="down")
    assert ar.new_trigger(st, 0, 100, 0) == 29.0


# ---------- run() ----------
@pytest.fixture
def vj(tmp_path, monkeypatch):
    monkeypatch.setenv("VJ_DIR", str(tmp_path / "vj"))
    monkeypatch.setenv("VAL_TODAY", "2026-12-01")
    (tmp_path / "vj" / "logs").mkdir(parents=True)
    return tmp_path / "vj"


def stock(tick="TKI", trig=213.0, price=200.0, **kw):
    d = {"ticker": tick, "alert_id": "trig_" + tick, "current_trigger": trig, "price_at_model": price,
         "model_date": "2026-11-21", "bear": 100, "base": 250.0, "bull": 300,
         "trigger_rule": "0.85 * base", "trigger_calc": {"kind": "mult", "of": "base", "k": 0.85, "step": 1.0, "mode": "down"}}
    d.update(kw)
    return d


def setup(vj, stocks, results):
    wl = {"owner_email": "x@example.com", "last_weekly_run": "old", "stocks": stocks}
    (vj / "watchlist.json").write_text(json.dumps(wl))
    (vj / "logs" / "auto_2026-12-01.json").write_text(json.dumps({"date": "2026-12-01", "rf_changed": False, "results": results}))


def res(tick, status="OK", base=250.0, price=200.0, **kw):
    d = {"ticker": tick, "status": status, "reason": "", "bear": 100, "base": base, "bull": 300, "price": price,
         "model_date": "2026-12-01", "model_files": [str(vj_root()) + "/tki_dcf/TKI.xlsx"], "source": "auto"}
    d.update(kw)
    return d


def vj_root():
    return os.path.dirname(os.environ["VJ_DIR"])


def load(vj, name):
    return json.loads((vj / name).read_text())


def test_under_2pct_not_moved(vj):
    # 0.85*251 = 213.35 -> 213 vs current 213 ... use 211 vs 213 (<1%)
    setup(vj, [stock(trig=213.0)], [res("TKI", base=248.0)])  # 210.8 -> 210; 210/213 = -1.4%
    ar.run()
    assert load(vj, "logs/alert_moves_2026-12-01.json") == []
    wl = load(vj, "watchlist.json")
    assert wl["stocks"][0]["base"] == 248.0 and wl["stocks"][0]["current_trigger"] == 213.0
    assert wl["last_weekly_run"] == "2026-12-01"
    assert wl["stocks"][0]["model_file"] == "tki_dcf/TKI.xlsx"
    assert wl["stocks"][0]["price_at_model"] == 200.0


def test_move_written_no_current_set(vj):
    setup(vj, [stock(trig=213.0)], [res("TKI", base=200.0)])  # 170
    ar.run()
    m = load(vj, "logs/alert_moves_2026-12-01.json")
    assert len(m) == 1 and m[0]["old"] == 213.0 and m[0]["new"] == 170.0
    assert m[0]["alert_id"] == "trig_TKI" and m[0]["retry_pending"] is False
    assert m[0]["at_or_above_price"] is False
    assert load(vj, "watchlist.json")["stocks"][0]["current_trigger"] == 213.0
    assert "## 2026-12-01 (daily Python refresh)" in (vj / "logs/history.md").read_text()


def test_at_or_above_price_flagged(vj):
    st = stock("TKO", trig=8.0, trigger_calc={"kind": "owner_x"})
    st["trigger_calc"] = {"kind": "mult", "of": "base", "k": 1.0, "step": 0.5, "mode": "down"}
    setup(vj, [st], [res("TKO", base=8.9, price=8.08)])
    ar.run()
    m = load(vj, "logs/alert_moves_2026-12-01.json")
    assert m[0]["new"] == 8.5 and m[0]["at_or_above_price"] is True


def test_failed_result_untouched(vj):
    setup(vj, [stock()], [res("TKI", status="FAILED", base=1.0, reason="gate")])
    before = (vj / "watchlist.json").read_text()
    ar.run()
    wl = load(vj, "watchlist.json")
    assert wl["stocks"][0]["base"] == 250.0 and wl["stocks"][0]["model_date"] == "2026-11-21"
    assert load(vj, "logs/alert_moves_2026-12-01.json") == []
    assert "gate" in (vj / "logs/history.md").read_text()


def test_owner_fixed_never_moved(vj):
    st = stock("TKL", trig=710.0, trigger_calc={"kind": "owner_fixed"})
    setup(vj, [st], [res("TKL", base=100.0)])
    ar.run()
    assert load(vj, "logs/alert_moves_2026-12-01.json") == []


def test_no_results_no_crash(vj):
    setup(vj, [stock()], [])
    ar.run()
    assert load(vj, "logs/alert_moves_2026-12-01.json") == []
    (vj / "logs" / "auto_2026-12-01.json").unlink()
    ar.run()
    assert load(vj, "logs/alert_moves_2026-12-01.json") == []


def test_every_stock_has_trigger_calc_matching_current_trigger():
    wl = json.load(open(REAL_WL))
    rm = ar.regime_multiplier(wl)
    tks = [s["ticker"] for s in wl["stocks"]]
    assert len(tks) == len(set(tks))  # the watchlist size changes; only duplicates are an error
    for s in wl["stocks"]:
        assert "trigger_calc" in s, s["ticker"]
        t = ar.new_trigger(s, s["bear"], s["base"], s["bull"], regime_mult=rm)
        if s["trigger_calc"]["kind"] == "owner_fixed":
            assert t is None
        else:
            if min(t, s["current_trigger"]) >= s["price_at_model"]:
                continue  # already triggered (TKE): its exact level does not matter until the next refresh
            if s.get("alert_paused"):
                continue  # a paused routine keeps its old trigger
            live = s.get("pending_trigger") or s["current_trigger"]  # a pending move is the trigger the calc should match
            assert abs(t / live - 1) <= 0.02, (s["ticker"], t, live)


def test_regime_multiplier_defaults_and_scales():
    assert ar.regime_multiplier({}) == 1.0
    assert ar.regime_multiplier({"regime": {"trigger_multiplier": 0.88}}) == 0.88
    assert ar.new_trigger(S("mult", of="base", k=1.0, step=0.01, mode="nearest"), 50, 100, 150, regime_mult=0.88) == 88.0
    assert ar.new_trigger(S("prob", w=[0.25, 0.5, 0.25], step=0.05, mode="down"), 40, 100, 160, regime_mult=0.88) == 88.0
    assert ar.new_trigger(S("mid_fixed", fixed=120, step=0.25, mode="down"), 80, 100, 150, regime_mult=0.88) == 88.0
    assert ar.new_trigger(S("owner_fixed"), 80, 100, 150, regime_mult=0.88) is None


def test_run_appends_valuation_history_and_diagnostics(vj):
    wl = {"owner_email": "x@example.com", "last_weekly_run": "old",
          "regime": {"name": "bear_caution", "trigger_multiplier": 0.88, "epoch_date": "2026-12-26"},
          "stocks": [stock(trig=213.0, diagnostics={"quality": {"grade": "Strong", "flags": []}})]}
    (vj / "watchlist.json").write_text(json.dumps(wl))
    diag = {"reverse_dcf": {"status": "ok", "implied_cagr": 0.08}, "method": "abc123def456"}
    (vj / "logs" / "auto_2026-12-01.json").write_text(json.dumps({
        "date": "2026-12-01", "rf_changed": False,
        "results": [res("TKI", base=250.0, diagnostics=diag)],
    }))
    ar.run()
    saved = load(vj, "watchlist.json")
    assert saved["stocks"][0]["diagnostics"]["reverse_dcf"] == diag["reverse_dcf"]
    assert saved["stocks"][0]["diagnostics"]["method"] == "abc123def456"
    assert saved["stocks"][0]["diagnostics"]["quality"] == {"grade": "Strong", "flags": []}
    m = load(vj, "logs/alert_moves_2026-12-01.json")
    # 0.85 * 250 * 0.88 = 187.0
    assert m[0]["new"] == 187.0
    hist = (vj / "logs/valuation_history.jsonl").read_text().strip().splitlines()
    assert len(hist) == 1
    row = json.loads(hist[0])
    assert (row["ticker"], row["base"], row["regime_mult"], row["epoch"], row["method"]) == (
        "TKI", 250.0, 0.88, "2026-12-26", "abc123def456"
    )


def test_bear_floor():
    s = S("mid_fixed", fixed=19.15, step=0.25, mode="down", floor="bear")
    assert ar.new_trigger(s, 18.12, 24, 39, regime_mult=0.88) == 18.0  # 0.88 x midpoint is 16.40, below Bear
    assert ar.new_trigger(s, 10.0, 24, 39, regime_mult=0.88) == 12.75  # floor not needed
