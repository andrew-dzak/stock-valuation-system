import json, os, types
import daily_crosscheck as dc


def test_new_flags_only(tmp_path, monkeypatch):
    j = tmp_path / "vj"; (j / "logs").mkdir(parents=True); (j / "crosscheck" / "configs").mkdir(parents=True)
    for t in ("TKI", "TKJ"): (j / "crosscheck" / "configs" / f"{t}.json").write_text("{}")
    wl = {"stocks": [{"ticker": "TKI", "cross_check": {"flag": False}}, {"ticker": "TKJ", "cross_check": {"flag": True}},
                     {"ticker": "TKA"}]}
    json.dump(wl, open(j / "watchlist.json", "w"))
    json.dump({"results": [{"ticker": t, "status": "OK"} for t in ("TKI", "TKJ", "TKA")] +
                          [{"ticker": "TKK", "status": "FAILED"}]}, open(j / "logs" / "auto_2026-11-26.json", "w"))
    monkeypatch.setenv("VJ_DIR", str(j)); monkeypatch.setenv("VAL_TODAY", "2026-11-26")
    calls = []

    def fake(cmd, **k):
        calls.append(cmd[2:])
        w = json.load(open(j / "watchlist.json"))
        for s in w["stocks"]:
            if s["ticker"] in ("TKI", "TKJ"): s["cross_check"] = {"flag": True, "status": "OK", "gap_vs_dcf": -0.25}
        json.dump(w, open(j / "watchlist.json", "w"))
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")
    monkeypatch.setattr(dc.subprocess, "run", fake)
    out = dc.main()
    assert calls == [["TKI", "TKJ"]]
    assert out["ran"] == ["TKI", "TKJ"] and out["new_flags"] == ["TKI"]
    assert json.load(open(j / "logs" / "crosscheck_2026-11-26.json"))["results"]["TKJ"]["flag"] is True


def test_nothing_to_run(tmp_path, monkeypatch):
    j = tmp_path / "vj"; (j / "logs").mkdir(parents=True); (j / "crosscheck" / "configs").mkdir(parents=True)
    json.dump({"stocks": []}, open(j / "watchlist.json", "w"))
    monkeypatch.setenv("VJ_DIR", str(j)); monkeypatch.setenv("VAL_TODAY", "2026-11-26")
    assert dc.main() == {"ran": [], "new_flags": [], "results": {}}
