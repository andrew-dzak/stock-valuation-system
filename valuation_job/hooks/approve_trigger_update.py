#!/usr/bin/env python3
"""PermissionRequest hook for the headless valuation job (loaded only via move_alerts.sh --settings).

Approves a RemoteTrigger call ONLY when it is a trigger/model-context update of one of the
watchlist's own price-alert routines. Anything else gets no decision (prints nothing), so Claude
Code's normal behaviour applies: the call is refused, as before.
Every call is logged to logs/trigger_hook.log.

Only active when the owner sets USE_TRIGGER_HOOK=1 in config.env.
"""
import json, os, re, sys, datetime, pathlib

JOB = pathlib.Path(__file__).resolve().parent.parent
LOG = JOB / "logs" / "trigger_hook.log"
ENV_ID = os.environ.get("ALERT_ENVIRONMENT_ID", "")  # config.env
ALLOWED_TOOLS = {"Bash", "WebFetch", "WebSearch", "mcp__Gmail__send_message"}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def log(msg):
    with LOG.open("a") as f:
        f.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {msg}\n")


def check(inp):
    """Return None if OK, else the reason for not approving."""
    if inp.get("tool_name") != "RemoteTrigger":
        return "not RemoteTrigger"
    ti = inp.get("tool_input") or {}
    if ti.get("action") != "update":
        return f"action {ti.get('action')!r} is not update"
    wl = json.loads((JOB / "watchlist.json").read_text())
    owner = wl["owner_email"].lower()
    ids = {s.get("alert_id"): s for s in wl["stocks"]}
    tid = ti.get("trigger_id")
    stock = ids.get(tid)
    if not stock:
        return f"trigger_id {tid} is not a watchlist alert"
    if str(stock.get("trigger_rule", "")).startswith("owner-fixed"):
        return f"{stock['ticker']} trigger is owner-fixed"
    body = ti.get("body") or {}
    extra = set(body) - {"name", "job_config"}
    if extra:
        return f"body has keys other than name/job_config: {sorted(extra)}"
    if "job_config" not in body:
        return "no job_config"
    ccr = (body["job_config"] or {}).get("ccr") or {}
    if set(body["job_config"]) - {"ccr"}:
        return "job_config has keys other than ccr"
    if not ENV_ID or ccr.get("environment_id") != ENV_ID:
        return "environment_id changed"
    sc = ccr.get("session_context") or {}
    tools = set(sc.get("allowed_tools") or [])
    if not tools or not tools <= ALLOWED_TOOLS:
        return f"allowed_tools not within {sorted(ALLOWED_TOOLS)}: {sorted(tools)}"
    if set(ccr) - {"environment_id", "session_context", "events"}:
        return f"ccr has extra keys: {sorted(set(ccr) - {'environment_id', 'session_context', 'events'})}"
    events = ccr.get("events") or []
    if len(events) != 1:
        return "events must hold exactly one message"
    msg = ((events[0].get("data") or {}).get("message") or {})
    prompt = msg.get("content")
    if msg.get("role") != "user" or not isinstance(prompt, str):
        return "event is not a user text message"
    if not prompt.startswith("You are a stock price alert agent"):
        return "prompt is not a price-alert prompt"
    tick = stock["ticker"]
    if tick not in prompt:
        return f"prompt does not mention {tick}"
    others = {e.lower() for e in EMAIL_RE.findall(prompt)} - {owner}
    if others:
        return f"prompt contains other email addresses: {sorted(others)}"
    if owner not in prompt.lower():
        return "prompt no longer emails the owner"
    return None


def main():
    try:
        inp = json.load(sys.stdin)
    except Exception as e:
        log(f"NO DECISION: bad input ({e})")
        return
    ti = inp.get("tool_input") or {}
    tag = f"{ti.get('action')} {ti.get('trigger_id')}"
    try:
        reason = check(inp)
    except Exception as e:
        reason = f"hook error: {e!r}"
    if reason:
        log(f"NO DECISION {tag}: {reason}")
        return
    log(f"APPROVED {tag} name={((ti.get('body') or {}).get('name'))!r}")
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PermissionRequest",
        "decision": {"behavior": "allow"}}}))


if __name__ == "__main__":
    main()
