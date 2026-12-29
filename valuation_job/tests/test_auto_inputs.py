import datetime as dt, importlib, json, os, sys, time
import pytest

B = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "builders")
sys.path.insert(0, B)
import auto_inputs  # noqa: E402


@pytest.fixture
def vj(tmp_path, monkeypatch):
    (tmp_path / "builders").mkdir()
    monkeypatch.setenv("VJ_DIR", str(tmp_path))
    return tmp_path


def put(vj, data):
    json.dump(data, open(vj / "builders" / "auto_inputs.json", "w"))


def now():
    return dt.datetime.now().isoformat()


def test_auto_returns_override_when_newer(vj):
    cfg = vj / "cfg_x.py"; cfg.write_text("x=1\n")
    os.utime(cfg, (time.time() - 60, time.time() - 60))
    put(vj, {"X": {"price": 12.5, "written_at": now()}})
    assert auto_inputs.auto("X", "price", 10.0, str(cfg)) == 12.5
    assert auto_inputs.auto("X", "fx", 1.1, str(cfg)) == 1.1          # key missing -> default
    assert auto_inputs.auto("Y", "price", 3.0, str(cfg)) == 3.0       # ticker missing -> default


def test_auto_ignores_override_when_cfg_newer(vj):
    cfg = vj / "cfg_x.py"; cfg.write_text("x=1\n")
    put(vj, {"X": {"price": 12.5, "written_at": (dt.datetime.now() - dt.timedelta(minutes=5)).isoformat()}})
    os.utime(cfg, None)  # hand edit after the auto entry
    assert auto_inputs.auto("X", "price", 10.0, str(cfg)) == 10.0


def test_no_file_gives_default_and_empty_note(vj):
    assert auto_inputs.auto("X", "price", 10.0, os.path.join(B, "cfg_tka.py")) == 10.0
    assert auto_inputs.auto_note("TKA") == ""


def test_auto_note(vj):
    cfg = vj / "builders" / "cfg_tka.py"; cfg.write_text("x=1\n"); os.utime(cfg, (time.time() - 60, time.time() - 60))
    put(vj, {"TKA": {"price": 90.5, "note": "AUTO-REFRESH 2026-11-26: price $90.50 (Yahoo close 2026-11-25). ",
                      "written_at": now()}})
    assert auto_inputs.auto_note("TKA").startswith("AUTO-REFRESH 2026-11-26")


CSV = ('Date,"1 Mo","3 Mo","2 Yr","10 Yr","30 Yr"\n'
       '11/24/2026,4.10,4.05,4.20,4.97,5.10\n'
       '11/21/2026,4.11,4.06,4.21,4.92,5.08\n')


def test_parse_treasury_csv():
    assert auto_inputs.parse_treasury_csv(CSV) == (0.0497, "2026-11-24")


def chart(closes, ts):
    return json.dumps({"chart": {"result": [{"meta": {"gmtoffset": -18000}, "timestamp": ts,
                                              "indicators": {"quote": [{"close": closes}]}}]}})


def test_fetch_market(vj, monkeypatch):
    monkeypatch.setenv("VAL_TODAY", "2026-11-26")  # the fake closes are from 2026-11-25
    json.dump({"stocks": [{"ticker": "TKA", "yahoo": "TKA"}, {"ticker": "TKF", "yahoo": "TKF.AS"}]},
              open(vj / "watchlist.json", "w"))
    t = int(dt.datetime(2026, 11, 25, 21, 0, tzinfo=dt.timezone.utc).timestamp())

    def fake(url):
        if "treasury.gov" in url: return CSV
        if "/TKF.AS?" in url: raise OSError("HTTP 404")
        return chart([100.0, 101.5, None], [t - 86400, t, t + 60])
    monkeypatch.setattr(auto_inputs, "_get_text", fake)
    m = auto_inputs.fetch_market(["TKA", "TKF"])
    assert m["closes"]["TKA"] == 101.5 and m["close_dates"]["TKA"] == "2026-11-25"
    assert "TKF" not in m["closes"] and any("TKF" in e for e in m["errors"])
    assert "EURUSD=X" not in m["closes"]  # no stock asks for it
    assert m["ust10y"] == 0.0497 and m["ust10y_date"] == "2026-11-24"


def test_extra_inputs_are_fetched_and_written(vj, monkeypatch):
    monkeypatch.setenv("VAL_TODAY", "2026-11-26")
    json.dump({"stocks": [{"ticker": "TKN", "yahoo": "TKN", "extra_inputs": {"fx": "EURUSD=X"}}, {"ticker": "TKP", "yahoo": "TKP",
              "extra_inputs": {"gold": "GC=F"}}]}, open(vj / "watchlist.json", "w"))
    t = int(dt.datetime(2026, 11, 25, 21, 0, tzinfo=dt.timezone.utc).timestamp())
    monkeypatch.setattr(auto_inputs, "_get_text", lambda u: CSV if "treasury.gov" in u else chart([1.15], [t]))
    m = auto_inputs.fetch_market(["TKN"])
    assert m["closes"] == {"TKN": 1.15, "EURUSD=X": 1.15}  # gold belongs to a stock that is not being refreshed
    put(vj, {"TKI": {"price": 1.0, "written_at": now()}})
    auto_inputs.write_entries(m, ["TKN"])
    d = json.load(open(vj / "builders" / "auto_inputs.json"))
    assert d["TKI"]["price"] == 1.0 and d["TKN"]["fx"] == 1.15  # other entries kept
    assert d["TKN"]["note"].startswith("AUTO-REFRESH 2026-11-26") and "fx EURUSD=X 1.1500" in d["TKN"]["note"]
