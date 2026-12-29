import datetime as dt, json, multiprocessing, os, sys, time
import pytest

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(VJ, "builders"))
import auto_inputs  # noqa: E402
import auto_refresh  # noqa: E402


def chart(c, ts):
    return json.dumps({"chart": {"result": [{"meta": {"gmtoffset": 0}, "timestamp": [ts], "indicators": {"quote": [{"close": [c]}]}}]}})


def test_stale_close_is_unavailable(tmp_path, monkeypatch):
    """a close older than 4 calendar days counts as unavailable."""
    json.dump({"stocks": [{"ticker": "TKA", "yahoo": "TKA"}, {"ticker": "TKI", "yahoo": "TKI"}]}, open(tmp_path / "watchlist.json", "w"))
    monkeypatch.setenv("VJ_DIR", str(tmp_path)); monkeypatch.setenv("VAL_TODAY", "2026-11-26")
    fresh = int(dt.datetime(2026, 11, 25, 21, tzinfo=dt.timezone.utc).timestamp())
    stale = int(dt.datetime(2026, 11, 19, 21, tzinfo=dt.timezone.utc).timestamp())
    monkeypatch.setattr(auto_inputs, "_get_text", lambda u: "Date,\"10 Yr\"\n11/25/2026,4.9\n" if "treasury" in u
                        else chart(10.0, stale if "/TKA?" in u else fresh))
    m = auto_inputs.fetch_market(["TKA", "TKI"])
    assert "TKI" in m["closes"] and "TKA" not in m["closes"]
    assert any("TKA" in e and "stale" in e for e in m["errors"])


def test_note_uses_val_today(tmp_path, monkeypatch):
    (tmp_path / "builders").mkdir(); monkeypatch.setenv("VJ_DIR", str(tmp_path)); monkeypatch.setenv("VAL_TODAY", "2026-12-01")
    auto_inputs.write_entries({"closes": {"TKI": 1.0}, "close_dates": {"TKI": "2026-11-30"}}, ["TKI"])
    assert json.load(open(tmp_path / "builders" / "auto_inputs.json"))["TKI"]["note"].startswith("AUTO-REFRESH 2026-12-01")


def test_bake_writes_overrides_into_cfg_defaults(tmp_path, monkeypatch):
    """after a good auto build the overrides become the cfg literals, so a later hand edit keeps them."""
    b = tmp_path / "builders"; b.mkdir(); monkeypatch.setenv("VJ_DIR", str(tmp_path))
    cfg = b / "cfg_tka.py"
    cfg.write_text('PX = auto("TKA", "price", 88.0, __file__)  # x\nM = auto("TKA", "fx_date", "2026-11-20", __file__)\n'
                   'Y = auto("TKAX", "price", 1.0, __file__)\n')
    os.utime(cfg, (time.time() - 60, time.time() - 60))
    json.dump({"TKA": {"price": 90.0, "fx_date": "2026-11-25", "written_at": dt.datetime.now().isoformat()}},
              open(b / "auto_inputs.json", "w"))
    assert auto_inputs.bake("TKA") == 2
    s = cfg.read_text()
    assert 'auto("TKA", "price", 90.0, __file__)  # x' in s and 'auto("TKA", "fx_date", "2026-11-25", __file__)' in s
    assert 'auto("TKAX", "price", 1.0, __file__)' in s
    assert (b / "cfg_tka.py.bak_auto").exists() or any(p.name.startswith("cfg_tka.py.bak_") for p in b.iterdir())
    os.utime(cfg, None)  # a later hand edit: values stay the fresh ones
    assert auto_inputs.auto("TKA", "price", 90.0, str(cfg)) == 90.0


def _vj(tmp_path, monkeypatch):
    j = tmp_path / "vj"; (j / "logs").mkdir(parents=True); (j / "builders").mkdir()
    monkeypatch.setenv("VJ_DIR", str(j)); monkeypatch.setenv("VAL_TODAY", "2026-11-26")
    return j


def test_helper_without_numeric_price_fails(tmp_path, monkeypatch):
    """Regression."""
    j = _vj(tmp_path, monkeypatch)
    p = j / "logs" / "h.json"
    p.write_text(json.dumps({"ticker": "TKB", "status": "OK", "price": None, "bear": 1, "base": 2, "bull": 3}))
    r = auto_refresh.apply_helper(str(p))
    assert r["status"] == "FAILED" and "price" in r["reason"]


def _apply(args):
    j, t = args
    os.environ["VJ_DIR"] = j; os.environ["VAL_TODAY"] = "2026-11-26"
    p = os.path.join(j, "logs", f"h_{t}.json")
    open(p, "w").write(json.dumps({"ticker": t, "status": "OK", "price": 5, "bear": 1, "base": 2, "bull": 3}))
    auto_refresh.apply_helper(p)


def test_parallel_helpers_keep_all_results(tmp_path, monkeypatch):
    """Regression."""
    j = _vj(tmp_path, monkeypatch)
    ts = [f"T{i}" for i in range(12)]
    with multiprocessing.get_context("fork").Pool(6) as pool:
        pool.map(_apply, [(str(j), t) for t in ts])
    got = {r["ticker"] for r in json.load(open(j / "logs" / "auto_2026-11-26.json"))["results"]}
    assert got == set(ts)


def test_check_only_escalates_tickers_refreshed_today(tmp_path, monkeypatch):
    import check_save
    j = _vj(tmp_path, monkeypatch)
    json.dump({"results": [{"ticker": "TKI", "status": "OK"}]}, open(j / "logs" / "auto_2026-11-26.json", "w"))
    rep = j / "logs" / "reply.txt"
    rep.write_text(json.dumps({"escalate": [{"ticker": "TKI", "reason": "base +12%"}, {"ticker": "TKL", "reason": "screen note"}],
                               "email_note": "n"}))
    check_save.main([str(rep)])
    d = json.load(open(j / "logs" / "check_2026-11-26.json"))
    assert [e["ticker"] for e in d["escalate"]] == ["TKI"]
    assert "TKL" in d.get("ignored", "")
