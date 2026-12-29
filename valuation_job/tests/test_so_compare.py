import json, os, subprocess, sys
import pytest

VJ_SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAY = "2026-11-25"


@pytest.fixture
def vj(tmp_path, monkeypatch):
    (tmp_path / "logs").mkdir()
    monkeypatch.setenv("VJ_DIR", str(tmp_path))
    monkeypatch.setenv("VAL_TODAY", TODAY)
    wl = {"owner_email": "x@example.com", "stocks": [
        {"ticker": "AAA", "base": 100.0, "bull": 150.0, "bear": 60.0},
        {"ticker": "ZZZ", "base": 0.0, "bull": 10.0, "bear": 0.0,
         "second_opinion": {"date": "2026-01-01", "base": 9}}]}
    (tmp_path / "watchlist.json").write_text(json.dumps(wl))
    for m in ("so_compare", "check_save"):
        sys.modules.pop(m, None)
    return tmp_path


def reply(**kw):
    d = {"ticker": "AAA", "status": "OK", "model_file": "m.xlsx", "bear": 50, "base": 130, "bull": 200,
         "key_assumptions": {"wacc": 0.09}}
    d.update(kw)
    return "Here you go:\n```json\n" + json.dumps(d) + "\n```\n"


def run_so(vj, text, ticker, capsys):
    import so_compare
    f = vj / "logs" / f"so_{ticker}_{TODAY}.json"
    f.write_text(text)
    so_compare.main([str(f), "--ticker", ticker])
    wl = json.load(open(vj / "watchlist.json"))
    return next(s for s in wl["stocks"] if s["ticker"] == ticker), capsys.readouterr().out


def test_so_diff_over_20_escalates(vj, capsys):
    s, out = run_so(vj, reply(base=130), "AAA", capsys)
    assert "ESCALATE AAA diff 0.3" in out
    so = s["second_opinion"]
    assert so["diff_pct"] == 0.3 and so["base"] == 130 and so["date"] == TODAY and so["model_file"] == "m.xlsx"
    res = json.load(open(vj / "logs" / f"so_result_{TODAY}.json"))
    assert res[-1]["escalate"] is True and res[-1]["current_base"] == 100.0


def test_so_small_diff_no_escalate(vj, capsys):
    s, out = run_so(vj, reply(base=105), "AAA", capsys)
    assert "ESCALATE" not in out and s["second_opinion"]["diff_pct"] == 0.05


def test_so_failed_is_recorded_with_date(vj, capsys):
    s, out = run_so(vj, reply(status="FAILED", reason_if_failed="no data"), "AAA", capsys)
    assert s["second_opinion"] == {"date": TODAY, "status": "FAILED: no data"}
    s, out = run_so(vj, "garbage not json", "AAA", capsys)
    assert s["second_opinion"]["date"] == TODAY and s["second_opinion"]["status"].startswith("FAILED")
    assert "ESCALATE" not in out


def test_so_zero_base_uses_bull(vj, capsys):
    s, out = run_so(vj, reply(ticker="ZZZ", base=8, bull=20, bear=0), "ZZZ", capsys)
    so = s["second_opinion"]
    assert so["diff_pct"] == 1.0
    assert so["status"] == "OK (current Base is $0; diff_pct compares Bull values)"
    assert "ESCALATE ZZZ" in out


def test_check_unparseable_escalates_all(vj, capsys):
    import check_save
    (vj / "logs" / f"auto_{TODAY}.json").write_text(json.dumps({"results": [
        {"ticker": "AAA", "status": "OK"}, {"ticker": "BBB", "status": "FAILED"}]}))
    f = vj / "reply.txt"
    f.write_text("sorry, no json here")
    check_save.main([str(f)])
    out = capsys.readouterr().out
    assert "ESCALATE AAA" in out and "ESCALATE BBB" in out
    c = json.load(open(vj / "logs" / f"check_{TODAY}.json"))
    assert [e["ticker"] for e in c["escalate"]] == ["AAA", "BBB"]
    assert c["escalate"][0]["reason"] == "check reply unparseable (fail-safe)"
    assert "unparseable" in c["email_note"]


def test_check_valid_reply(vj, capsys):
    import check_save
    json.dump({"results": [{"ticker": "AAA", "status": "OK"}]}, open(vj / "logs" / f"auto_{TODAY}.json", "w"))  # refreshed today
    f = vj / "reply.txt"
    f.write_text('```json\n{"escalate":[{"ticker":"AAA","reason":"base +12%"}],"email_note":"ok"}\n```')
    check_save.main([str(f)])
    assert "ESCALATE AAA" in capsys.readouterr().out
    c = json.load(open(vj / "logs" / f"check_{TODAY}.json"))
    assert c == {"escalate": [{"ticker": "AAA", "reason": "base +12%"}], "email_note": "ok"}


def test_check_prompt_assembly_dry(vj):
    (vj / "CHECK.md").write_text("CHECK RULES")
    (vj / "logs" / f"route_{TODAY}.json").write_text('{"mode":"daily"}')
    env = dict(os.environ, VJ_DIR=str(vj), VAL_TODAY=TODAY, SONNET_DRY="1")
    r = subprocess.run(["bash", os.path.join(VJ_SRC, "run_sonnet.sh"), "check"], env=env,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "CHECK RULES" in r.stdout and '"mode":"daily"' in r.stdout
    assert "auto: missing" in r.stdout and "precheck: missing" in r.stdout
