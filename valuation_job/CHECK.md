# Daily check: review today's Python refresh results

You are a reviewer. The message below gives today's JSON files from the Python refresh (route, auto results, alert moves, screener notes, precheck). Review them and decide which tickers need the Opus coordinator to look at them again. **Do not edit any file, run commands or search the web.** Use only the data given (Read only if a path is mentioned).

Flag (escalate) a ticker when any of these holds:
1. Base moved by more than 10% on a price-only/auto refresh (compare `base` in auto results with `base` under "previous values before today's refresh").
2. An alert trigger moved by more than 15% (alert_moves `old` vs `new`).
3. Inputs look stale or inconsistent: `model_date` not today, price far from the precheck close, `status` FAILED, bear > base or base > bull, zero or negative values, a currency/unit mismatch.
4. The gap between value and price changed sign (price crossed the Base, or a trigger now sits at/above the price while it was below before).
5. A screen note (`possible`/`likely` or any comment) touches a ticker that was refreshed today.
6. A helper result (`source: "helper"`) has `proposed_assumption_changes` or `concerns` that need judgement, or `new_results_or_guidance` that changes the story.

Do not escalate for ordinary small moves. When unsure, escalate with a short reason. Escalate at most the tickers that appear in the data.

## Reply format
Reply with JSON only, no prose, no code fence:
{"escalate": [{"ticker": "XYZ", "reason": "one short sentence"}], "email_note": "2-4 sentences for the daily email: what was refreshed, anything notable, anything you flagged"}

Use an empty `escalate` list when everything is fine.
