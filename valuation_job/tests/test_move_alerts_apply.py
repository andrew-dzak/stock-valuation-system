import json
import pytest
import apply_results as ar


@pytest.fixture
def vj(tmp_path, monkeypatch):
    monkeypatch.setenv("VJ_DIR", str(tmp_path / "vj"))
    monkeypatch.setenv("VAL_TODAY", "2026-12-01")
    (tmp_path / "vj" / "logs").mkdir(parents=True)
    return tmp_path / "vj"


def stock(tick, trig, **kw):
    d = {"ticker": tick, "alert_id": "trig_" + tick, "current_trigger": trig, "price_at_model": 200.0,
         "model_date": "2026-11-21", "bear": 100, "base": 250.0, "bull": 300,
         "trigger_calc": {"kind": "mult", "of": "base", "k": 0.85, "step": 1.0, "mode": "down"}}
    d.update(kw)
    return d


def setup(vj, stocks, moves):
    (vj / "watchlist.json").write_text(json.dumps({"owner_email": "x@e.com", "stocks": stocks}))
    (vj / "logs/alert_moves_2026-12-01.json").write_text(json.dumps(moves))


def mv(tick, old, new, price=200.0):
    return {"ticker": tick, "alert_id": "trig_" + tick, "old": old, "new": new, "rule": "r",
            "at_or_above_price": new >= price, "price": price, "retry_pending": False}


def reply(vj, items):
    p = vj / "reply.json"
    p.write_text(json.dumps(items))
    return str(p)


def wl(vj):
    return json.loads((vj / "watchlist.json").read_text())["stocks"]


def result(vj):
    return json.loads((vj / "logs/alert_result_2026-12-01.json").read_text())


def test_moved_sets_current(vj):
    setup(vj, [stock("TKI", 213.0, pending_trigger=170.0, pending_trigger_note="x")], [mv("TKI", 213.0, 170.0)])
    ar.finish_alerts(reply(vj, [{"ticker": "TKI", "status": "MOVED", "detail": "ok"}]))
    s = wl(vj)[0]
    assert s["current_trigger"] == 170.0
    assert "pending_trigger" not in s and "pending_trigger_note" not in s
    assert result(vj)[0]["status"] == "MOVED"


def test_refused_sets_pending_and_action_needed(vj):
    setup(vj, [stock("TKI", 213.0), stock("TKK", 9.5)], [mv("TKI", 213.0, 170.0), mv("TKK", 9.5, 8.0)])
    ar.finish_alerts(reply(vj, [{"ticker": "TKI", "status": "REFUSED", "detail": "needs approval"}]))
    a, i = wl(vj)
    assert a["current_trigger"] == 213.0 and a["pending_trigger"] == 170.0
    assert a["pending_trigger_note"] == "2026-12-01: REFUSED needs approval"
    assert i["pending_trigger"] == 8.0 and i["pending_trigger_note"].startswith("2026-12-01: FAILED")
    r = {x["ticker"]: x for x in result(vj)}
    assert r["TKI"]["status"] == "REFUSED" and r["TKI"]["new"] == 170.0 and r["TKI"]["old"] == 213.0
    assert r["TKK"]["status"] == "FAILED"


def test_missing_reply_all_refused(vj):
    setup(vj, [stock("TKI", 213.0)], [mv("TKI", 213.0, 170.0)])
    ar.finish_alerts(str(vj / "nope.json"))
    assert result(vj)[0]["status"] == "REFUSED" and result(vj)[0]["detail"] == "no reply"
    assert wl(vj)[0]["pending_trigger"] == 170.0


def test_old_pending_is_retried(vj):
    (vj / "logs").mkdir(exist_ok=True)
    # TKI refreshed with <2% change but has an old pending trigger -> still a retry move
    st = stock("TKI", 213.0, pending_trigger=190.0, pending_trigger_note="old")
    (vj / "watchlist.json").write_text(json.dumps({"owner_email": "x", "stocks": [st]}))
    res = {"ticker": "TKI", "status": "OK", "bear": 100, "base": 250.0, "bull": 300, "price": 200.0,
           "model_date": "2026-12-01", "model_files": [], "source": "auto"}
    (vj / "logs/auto_2026-12-01.json").write_text(json.dumps({"results": [res]}))
    ar.run()
    m = json.loads((vj / "logs/alert_moves_2026-12-01.json").read_text())
    assert len(m) == 1 and m[0]["retry_pending"] is True and m[0]["new"] == 212.0
    # pending stock NOT in today's results is retried too
    (vj / "logs/auto_2026-12-01.json").write_text(json.dumps({"results": []}))
    ar.run()
    m = json.loads((vj / "logs/alert_moves_2026-12-01.json").read_text())
    assert len(m) == 1 and m[0]["retry_pending"] is True


def test_paused_alert_is_never_moved(vj):
    # P1 was refreshed with a big change, P2 only carries an old pending trigger; both alerts are paused
    p1 = stock("P1", 100.0, alert_paused="owner request")
    p2 = stock("P2", 100.0, alert_paused="owner request", pending_trigger=90.0, pending_trigger_note="old")
    (vj / "watchlist.json").write_text(json.dumps({"owner_email": "x", "stocks": [p1, p2]}))
    res = {"ticker": "P1", "status": "OK", "bear": 100, "base": 250.0, "bull": 300, "price": 200.0,
           "model_date": "2026-12-01", "model_files": [], "source": "auto"}
    (vj / "logs/auto_2026-12-01.json").write_text(json.dumps({"results": [res]}))
    assert ar.run() == []
    a, b = wl(vj)
    assert a["current_trigger"] == 100.0 and "pending_trigger" not in a
    assert "pending_trigger" not in b and "pending_trigger_note" not in b
