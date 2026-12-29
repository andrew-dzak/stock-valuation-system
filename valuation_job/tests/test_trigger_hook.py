"""The job's trigger hook accepts a TKG alert move with the live alert's opening line, and still refuses other prompts."""
import importlib.util, json, os

import pytest

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("hook", os.path.join(VJ, "hooks", "approve_trigger_update.py"))
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)
OWNER = "owner@example.com"
hook.ENV_ID = "env_test"


@pytest.fixture(autouse=True)
def job(tmp_path, monkeypatch):
    (tmp_path / "watchlist.json").write_text(json.dumps({"owner_email": OWNER, "stocks": [{"ticker": "TKG", "alert_id": "trig_tkg"}]}))
    monkeypatch.setattr(hook, "JOB", tmp_path)


OPENING = "You are a stock price alert agent for an ETF. Run this check once, then stop."


def call(opening, to=OWNER, trigger_id="trig_tkg"):
    prompt = f"{opening}\n\nTASK: closing price of ticker TKG.\n- To: {to}"
    return hook.check({"tool_name": "RemoteTrigger", "tool_input": {"action": "update", "trigger_id": trigger_id, "body": {
        "name": "TKG ETF price alert", "job_config": {"ccr": {
            "environment_id": hook.ENV_ID, "session_context": {"allowed_tools": sorted(hook.ALLOWED_TOOLS)},
            "events": [{"data": {"message": {"role": "user", "content": prompt}}}]}}}}})


def test_tkg_opening_is_accepted():
    assert call(OPENING) is None


def test_other_prompts_are_still_refused():
    assert "not a price-alert prompt" in call("You are an ETF price alert agent. Run this check once, then stop.")
    assert "other email" in call(OPENING, to=OWNER + ", other@example.com")
    assert "not a watchlist alert" in call(OPENING, trigger_id="trig_unknown")


def test_nothing_is_approved_without_an_environment_id(monkeypatch):
    monkeypatch.setattr(hook, "ENV_ID", "")
    assert call(OPENING) == "environment_id changed"
