import json, os, subprocess, sys
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAY = "2026-11-25"
OWNER = "owner@example.com"


def mk(tmp_path, files=None, stocks=None, prerun=True):
    (tmp_path / "logs").mkdir()
    (tmp_path / "outbox").mkdir()
    stocks = stocks if stocks is not None else [
        {"ticker": "AAA", "base": 120.0, "bear": 60.0, "bull": 200.0, "current_trigger": 100.0,
         "trigger_rule": "base x 0.85", "price_at_model": 110.0}]
    (tmp_path / "watchlist.json").write_text(json.dumps({"owner_email": OWNER, "stocks": stocks}))
    if prerun:
        old = [dict(s, base=100.0, bear=50.0, bull=180.0) for s in stocks]
        (tmp_path / "logs" / f"watchlist_prerun_{TODAY}.json").write_text(
            json.dumps({"owner_email": OWNER, "stocks": old}))
    for name, data in (files or {}).items():
        (tmp_path / "logs" / f"{name}_{TODAY}.json").write_text(json.dumps(data))
    return tmp_path


def run(tmp_path, *args):
    env = dict(os.environ, VJ_DIR=str(tmp_path), VAL_TODAY=TODAY)
    return subprocess.run([sys.executable, "-I", os.path.join(HERE, "compose_email.py"), *args],
                          capture_output=True, text=True, env=env)


AUTO = {"date": TODAY, "rf_changed": False, "results": [
    {"ticker": "AAA", "status": "OK", "reason": "price", "bear": 60.0, "base": 120.0, "bull": 200.0,
     "price": 110.0, "model_date": TODAY, "model_files": ["aaa_dcf/AAA_DCF_2026-11-25.xlsx"], "source": "auto"}]}
ROUTE = {"date": TODAY, "mode": "daily", "tickers": {"AAA": {"route": "auto", "why": ["price moved 16%"]}},
         "second_opinion": None, "opus": []}


def email_file(tmp_path):
    fs = list((tmp_path / "outbox").glob("email_*.txt"))
    assert len(fs) == 1
    return fs[0]


def test_no_email_on_quiet_day(tmp_path):
    mk(tmp_path, {"route": {"date": TODAY, "tickers": {}, "opus": []}, "check": {"escalate": [], "email_note": ""}})
    r = run(tmp_path)
    assert r.returncode == 0
    assert "no email (quiet day)" in r.stdout
    assert not list((tmp_path / "outbox").glob("email_*.txt"))


def test_action_needed_first(tmp_path):
    stocks = [{"ticker": "AAA", "base": 120.0, "bear": 60.0, "bull": 200.0, "current_trigger": 100.0,
               "pending_trigger": 102.0, "trigger_rule": "base x 0.85", "price_at_model": 110.0},
              {"ticker": "OLD", "base": 10.0, "bear": 5.0, "bull": 20.0, "current_trigger": 8.0,
               "pending_trigger": 7.0, "trigger_rule": "bear", "price_at_model": 9.0}]
    mk(tmp_path, {"route": ROUTE, "auto": AUTO,
                  "alert_result": [{"ticker": "AAA", "old": 100.0, "new": 102.0, "status": "REFUSED",
                                    "detail": "hook", "at_or_above_price": False}]}, stocks=stocks)
    r = run(tmp_path)
    body = email_file(tmp_path).read_text()
    assert "ACTION NEEDED" in body.split("\n")[1]
    assert body.split("\n")[3].startswith("ACTION NEEDED: ALERT UPDATES PENDING")
    first = body.index("ACTION NEEDED: ALERT UPDATES PENDING")
    assert first < body.index("Python/Sonnet daily refresh")
    assert "OLD" in body[first:body.index("Python/Sonnet daily refresh")]  # earlier-day pending too
    assert "base x 0.85" in body


def test_pending_fires_at_next_close(tmp_path):
    stocks = [{"ticker": "AAA", "base": 120.0, "bear": 60.0, "bull": 200.0, "current_trigger": 100.0,
               "pending_trigger": 115.0, "trigger_rule": "base", "price_at_model": 110.0}]
    mk(tmp_path, {"route": ROUTE, "auto": AUTO}, stocks=stocks)
    run(tmp_path)
    assert "fires at next close" in email_file(tmp_path).read_text()


def test_merges_opus_part(tmp_path):
    mk(tmp_path, {"route": ROUTE, "auto": AUTO})
    (tmp_path / "outbox" / f"opus_{TODAY}.md").write_text("OPUS SAYS HELLO\n")
    run(tmp_path)
    body = email_file(tmp_path).read_text()
    assert "Opus review (escalated stocks)" in body
    assert "OPUS SAYS HELLO" in body
    assert body.index("OPUS SAYS HELLO") < body.index("Python/Sonnet daily refresh")
    assert body.rstrip().endswith("This is an automated model update, not investment advice.")


def test_opus_only_day_sends(tmp_path):
    mk(tmp_path)
    (tmp_path / "outbox" / f"opus_{TODAY}.md").write_text("x\n")
    r = run(tmp_path)
    assert email_file(tmp_path).exists()


def test_subject_counts(tmp_path):
    so = [{"ticker": "AAA", "status": "OK", "current_base": 120, "so_base": 125, "diff_pct": 0.04,
           "escalate": False, "model_file": "second_opinion/AAA/x.xlsx", "key_assumptions": "wacc"}]
    cc = {"ran": ["AAA"], "new_flags": ["AAA"], "results": {"AAA": {"other_bear": 1, "other_base": 2,
          "other_bull": 3, "dcf_base": 120, "gap_vs_dcf": -0.3, "flag": True, "status": "OK"}}}
    al = [{"ticker": "AAA", "old": 100.0, "new": 102.0, "status": "MOVED", "detail": "", "at_or_above_price": False}]
    mk(tmp_path, {"route": ROUTE, "auto": AUTO, "alert_result": al, "so_result": so, "crosscheck": cc})
    run(tmp_path)
    subj = email_file(tmp_path).read_text().split("\n")[1]
    assert subj == (f"Subject: Valuation update {TODAY}: 1 refreshed, 1 alerts moved, "
                    "1 second opinions, 1 cross-check flags")


def test_subject_action_needed(tmp_path):
    stocks = [{"ticker": "AAA", "base": 1, "bear": 1, "bull": 1, "current_trigger": 1, "pending_trigger": 2,
               "trigger_rule": "r"}]
    mk(tmp_path, {"route": ROUTE, "auto": AUTO}, stocks=stocks)
    run(tmp_path)
    assert email_file(tmp_path).read_text().split("\n")[1].endswith(", ACTION NEEDED")


def test_table_shows_old_new(tmp_path):
    al = [{"ticker": "AAA", "old": 85.0, "new": 102.0, "status": "MOVED", "detail": "", "at_or_above_price": False}]
    mk(tmp_path, {"route": ROUTE, "auto": AUTO, "alert_result": al})
    run(tmp_path)
    body = email_file(tmp_path).read_text()
    assert "price moved 16%" in body
    assert "100.00 > 120.00" in body and "85.00 > 102.00" in body
    assert "+9.1%" in body


def test_failures_and_failed_items(tmp_path):
    auto = json.loads(json.dumps(AUTO))
    auto["results"].append({"ticker": "BBB", "status": "FAILED", "reason": "Bear > Base", "source": "auto"})
    mk(tmp_path, {"route": ROUTE, "auto": auto, "failures": ["screener crashed"]})
    run(tmp_path)
    body = email_file(tmp_path).read_text()
    assert "BBB" in body and "Bear > Base" in body and "screener crashed" in body


def test_second_file_gets_time_suffix(tmp_path):
    mk(tmp_path, {"route": ROUTE, "auto": AUTO})
    run(tmp_path)
    run(tmp_path)
    fs = sorted(p.name for p in (tmp_path / "outbox").glob("email_*.txt"))
    assert len(fs) == 2 and fs[0] == f"email_{TODAY}.txt" and fs[1].startswith(f"email_{TODAY}_")


def test_for_opus_prints_no_file_no_opus_section(tmp_path):
    mk(tmp_path, {"route": ROUTE, "auto": AUTO, "check": {"escalate": [{"ticker": "AAA", "reason": "odd"}],
                                                          "email_note": "looks fine"}})
    (tmp_path / "outbox" / f"opus_{TODAY}.md").write_text("OPUSPART\n")
    r = run(tmp_path, "--for-opus")
    assert "Python/Sonnet daily refresh" in r.stdout and "odd" in r.stdout and "looks fine" in r.stdout
    assert "OPUSPART" not in r.stdout
    assert not list((tmp_path / "outbox").glob("email_*.txt"))


def test_missing_inputs_dont_crash(tmp_path):
    (tmp_path / "logs").mkdir(); (tmp_path / "outbox").mkdir()
    r = run(tmp_path)
    assert r.returncode == 0, r.stderr
    r = run(tmp_path, "--for-opus")
    assert r.returncode == 0, r.stderr
    # watchlist present, only crosscheck file with garbage
    (tmp_path / "logs" / f"auto_{TODAY}.json").write_text("{not json")
    assert run(tmp_path).returncode == 0


def test_header_format_matches_send_mail(tmp_path):
    mk(tmp_path, {"route": ROUTE, "auto": AUTO})
    run(tmp_path)
    lines = email_file(tmp_path).read_text().split("\n")
    assert lines[0] == f"To: {OWNER}"
    assert lines[1].startswith("Subject: ") and len(lines[1]) > len("Subject: ")
    assert lines[2] == ""


def checks(new):
    return {"warnings": [{"ticker": "AAA", "kind": "double count", "text": "remove it", "new": new}], "errors": ["BBB: timeout"]}


def test_new_model_warning_sends_email(tmp_path):
    mk(tmp_path, {"model_checks": checks(True)})
    run(tmp_path)
    body = email_file(tmp_path).read_text()
    assert "- NEW AAA double count: remove it" in body and "could not check BBB" in body


def test_old_model_warning_alone_stays_quiet(tmp_path):
    mk(tmp_path, {"model_checks": checks(False)})
    assert "no email" in run(tmp_path).stdout


def forecasts(new):
    return {"warnings": [{"ticker": "AAA", "kind": "sales gap", "year_end": "2027-12-31", "gap": -0.3, "text": "ours vs theirs", "new": new},
                         {"ticker": "CCC", "kind": "sales gap", "year_end": "2028-01-31", "gap": 0.21, "text": "known one", "new": False},
                         {"ticker": "DDD", "kind": "forecast change", "year_end": "2027-12-31", "text": "old change", "new": False}],
            "errors": ["BBB: timeout"]}


def test_new_forecast_warning_sends_email(tmp_path):
    mk(tmp_path, {"forecast_checks": forecasts(True)})
    run(tmp_path)
    body = email_file(tmp_path).read_text()
    assert "- NEW AAA sales gap: ours vs theirs" in body and "reported before: CCC 2028-01 +21%" in body
    assert "could not check BBB" in body and "known one" not in body and "old change" not in body


def test_known_forecast_warnings_alone_stay_quiet(tmp_path):
    mk(tmp_path, {"forecast_checks": forecasts(False)})
    assert "no email" in run(tmp_path).stdout


def test_exchange_rate_error_is_shown(tmp_path):
    mk(tmp_path, {"auto": AUTO, "route": ROUTE, "precheck": {"stocks": {"TKN": {"fx_error": "timeout"}}}})
    run(tmp_path)
    assert "TKN: exchange rate not checked (timeout)" in email_file(tmp_path).read_text()


def test_paused_alert_is_not_action_needed(tmp_path):
    stocks = [{"ticker": "PSD", "base": 120.0, "bear": 60.0, "bull": 200.0, "current_trigger": 100.0,
               "pending_trigger": 90.0, "trigger_rule": "base", "price_at_model": 110.0, "alert_paused": "owner request"}]
    mk(tmp_path, {"route": ROUTE, "auto": AUTO}, stocks=stocks)
    run(tmp_path)
    assert "ACTION NEEDED" not in email_file(tmp_path).read_text()
