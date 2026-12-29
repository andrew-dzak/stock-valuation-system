"""Smoke tests for run_job.sh control flow: every step is a stub, claude is a fake (CLAUDE_BIN)."""
import json, os, shutil, subprocess
import pytest

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.environ.get("RUN_DAILY_UNDER_TEST", os.path.join(VJ, "run_job.sh"))
T = "2026-11-26"

STUB_PY = r'''
import json, os, sys
T = os.environ["VAL_TODAY"]; name = os.path.basename(sys.argv[0]); a = sys.argv[1:]
open("calls.log", "a").write(name + " " + " ".join(a) + "\n")
w = lambda p, d: json.dump(d, open(p, "w"))
if name == "precheck.py":
    if a[0] == "check": w(f"logs/precheck_{T}.json", {"mode": "targeted", "errors": [], "stocks": {}})
    elif a[0] == "screen-save": sys.stdin.read()
    elif a[0] == "route":
        if os.environ.get("STUB_ROUTE") == "fail": sys.exit(1)
        w(f"logs/route_{T}.json", {"date": T, "mode": "targeted", "second_opinion": None, "opus": [],
          "tickers": {"TKA": {"route": "auto", "why": ["p"]}, "TKB": {"route": "helper", "why": ["p"]},
                      "TKI": {"route": "auto", "why": ["p"]}}})
    elif a[0] == "brief": print("brief")
elif name == "auto_refresh.py":
    w(f"logs/auto_{T}.json", {"rf_changed": False, "results": [{"ticker": "TKA", "status": "FAILED", "reason": "gate"},
                                                             {"ticker": "TKI", "status": "OK"}]})
elif name == "apply_results.py" and a[0] == "run":
    w(f"logs/alert_moves_{T}.json", [{"ticker": "TKA", "old": 1, "new": 2}, {"ticker": "TKI", "old": 1, "new": 2}])
'''


@pytest.fixture
def box(tmp_path):
    j = tmp_path / "vj"; (j / "logs").mkdir(parents=True); (j / "dashboard").mkdir(); (j / "outbox").mkdir()
    shutil.copy(SCRIPT, j / "run_job.sh")
    for n in ("precheck.py", "auto_refresh.py", "apply_results.py", "daily_crosscheck.py", "compose_email.py", "sync_diagnostics.py", "fundamentals.py", "cycle.py", "model_checks.py", "forecast_checks.py", "dashboard/build_page.py"):
        (j / n).write_text(STUB_PY)
    for n in ("run_sonnet.sh", "move_alerts.sh"):
        (j / n).write_text('#!/bin/bash\necho "$(basename $0) $*" >> calls.log\n'); (j / n).chmod(0o755)
    (j / "JOB.md").write_text("JOB"); (j / "SCREENER.md").write_text("SCREEN")
    (j / "watchlist.json").write_text('{"stocks": []}')
    fake = tmp_path / "claude"
    fake.write_text('#!/bin/bash\nprintf "%s\\n=====\\n" "$2" >> "$(dirname $0)/prompts.txt"\n'
                    'echo "BG=$CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS" >> "$(dirname $0)/env.txt"\n'
                    'case "$*" in *"--model sonnet"*) echo \'{"stocks": []}\';; '
                    '*"--model opus"*) [ "${STUB_OPUS_PART:-1}" = 1 ] && echo part > "outbox/opus_$VAL_TODAY.md";; esac\n'
                    'exit ${STUB_OPUS_RC:-0}\n')
    fake.chmod(0o755)

    def run(**env):
        e = dict(os.environ, VJ_DIR=str(j), VAL_TODAY=T, DRY_RUN="1", ALLOW_EMPTY="1", CLAUDE_BIN=str(fake), **env)
        subprocess.run(["bash", str(j / "run_job.sh")], cwd=j, env=e, timeout=60)
        p = tmp_path / "prompts.txt"
        return [x for x in (p.read_text().split("=====\n") if p.exists() else []) if x.startswith("JOB")]
    return j, run


def test_failed_and_missing_results_reach_opus(box):
    j, run = box
    opus = run()
    assert len(opus) == 1
    esc = opus[0].split("Escalated tickers (handle ONLY these): ")[1].split("\n")[0]
    assert "TKA" in esc and "TKB" in esc and "TKI" not in esc


def test_opus_failure_keeps_python_alert_moves(box):
    j, run = box
    run(STUB_OPUS_RC="1")
    moves = {m["ticker"] for m in json.load(open(j / "logs" / f"alert_moves_{T}.json"))}
    assert moves == {"TKA", "TKI"}
    assert any("opus" in f for f in json.load(open(j / "logs" / f"failures_{T}.json")))


def test_route_failure_runs_opus_fallback(box):
    j, run = box
    opus = run(STUB_ROUTE="fail")
    assert len(opus) == 1 and "ALL (precheck failed)" in opus[0]


def test_rerun_keeps_first_prerun_snapshot(box):
    j, run = box
    run()
    (j / "watchlist.json").write_text('{"stocks": [{"ticker": "CHANGED"}]}')
    run()
    assert "CHANGED" not in (j / "logs" / f"watchlist_prerun_{T}.json").read_text()


def test_opus_exit0_without_its_part_keeps_moves(box):
    """Opus was cut off waiting for a background helper, exited 0, wrote no part."""
    j, run = box
    run(STUB_OPUS_PART="0")
    assert {m["ticker"] for m in json.load(open(j / "logs" / f"alert_moves_{T}.json"))} == {"TKA", "TKI"}
    assert any("opus" in f for f in json.load(open(j / "logs" / f"failures_{T}.json")))


def test_opus_completed_drops_its_moves(box):
    j, run = box
    run()
    assert {m["ticker"] for m in json.load(open(j / "logs" / f"alert_moves_{T}.json"))} == {"TKI"}


def test_opus_waits_for_background_helpers(box):
    j, run = box
    run()
    bg = [l for l in (j.parent / "env.txt").read_text().splitlines()]
    assert any(l.startswith("BG=") and l[3:].isdigit() and int(l[3:]) >= 3600000 for l in bg)
