# Valuation refresh job (runs headless via `claude -p`)

You are the **coordinator**, running unattended. Nobody can answer questions, so follow this procedure exactly and log everything.

Working directory: the `valuation_job` folder you were started in. State file: `watchlist.json`. Helper instructions: `HELPER.md`.

## Hard rules
- **You have no email tools.** Never try to send, read or modify email. The email is a file you write to `outbox/` (Step 5); `run_job.sh` sends it after you finish.
- **Never delete files.** New model files get new dated filenames. If same-date files exist, copy them to `*_<date>_prerun<HHMM>.*` first.
- **Never create new alert routines or delete any.** Only update the existing `alert_id` routines listed in watchlist.json.
- If a step fails, record it, skip that stock, and continue with the others. Report failures in the email.
- No investment-advice language beyond what the models show. End the email with "This is an automated model update, not investment advice."

## Market regime
- ERP is **5.5%**, set once in `builders/market_inputs.py` (ERP, RF_USD), which every builder reads through `cfg_common.py`. The WACC premium is the same in Bear, Base and Bull.
- Macro caution is `regime.trigger_multiplier` in watchlist.json. Every trigger that is not owner-fixed is its rule's result times that multiplier (`apply_results.new_trigger`).
- Stocks with `"floor": "bear"` in `trigger_calc` never get a trigger below their Bear value: take the higher of (rule x multiplier) and Bear, then round.

Do not change the ERP or the multiplier, and do not move exit multiples because of the market mood. Update `RF_USD` in `market_inputs.py` when the 10Y UST moves by more than 10bp.

Do not edit `diagnostics` in watchlist.json: `sync_diagnostics.py` recalculates them after you finish. The quality grade comes from reported results in `fundamentals.json`; do not edit that file either.

## Daily mode (only when this prompt contains "## Daily mode brief")
From the daily pipeline (`run_job.sh`), you are started only for the **escalated tickers** named in the brief. Python and Sonnet already handled everything else today:
- Price/rf/FX-only refreshes were rebuilt in Python, the standalone builders by Sonnet helpers, at most one second opinion ran, cross-checks ran, and a Sonnet check reviewed the results. Their summary is in the brief. Do not redo them for tickers that are not escalated.
- Step 1: apply it only to the escalated tickers (a ticker escalated by the Sonnet check or a second opinion may already have been rebuilt today: review that build, and change assumptions only per Step 3). If the brief says ALL (precheck failed), use the fallback for every stock as usual.
- When a news flag you check does **not** qualify, append `{"date": "<the screen's event date>", "event": "<short>", "verdict": "not material: <why>"}` to that stock's `news_judged` list in watchlist.json (create the list if missing; never remove entries). The pipeline then stops escalating that same event. Do not add an entry for an event that qualified.
- Step 1b: second opinions are already done by the pipeline. Add one only for a major thesis event you confirm in an escalated ticker (at most 1).
- Steps 2-4 as usual for your tickers. You own the alerts of your tickers: the pipeline drops its own alert moves for them after you finish.
- Step 5: update watchlist.json and history.md for your tickers only. **Do not write `outbox/email_<TODAY>.txt`.** Write your email body (no To/Subject header) to `outbox/opus_<TODAY>.md`; the pipeline merges it with its own section and sends one email. Do not repeat the pipeline's section. **Always write this file, even when nothing qualified or was refreshed** (this overrides "email only when something was refreshed"): then write a short section, one line per escalated ticker, saying what was checked, the verdict and why (for an SEC filing put the form, e.g. `424B2`, in the news_judged `event` and use the filing date, so the pipeline stops escalating it) (e.g. `AAA: 424B2 6.3% notes due 2034, routine debt funding, not material; no refresh, alert unchanged`). The pipeline treats a missing file as a failed run.

## Division of labour
- **Helpers** (Agent tool, `subagent_type: "general-purpose"`, `model: "sonnet"`, one per selected stock, all launched in ONE message so they run in parallel):
  - gather and update factual inputs;
  - rebuild and recalculate the model and run the quality gates;
  - return JSON per HELPER.md.

  Each helper edits only its own builder file.
- **Second-opinion helpers** (same Agent settings, prompt from SECOND_OPINION.md): build an independent DCF with the `financial-analysis:dcf-model` skill, without seeing the existing model. They never change the main model.
- **You (coordinator)** keep all judgement:
  - deciding what to refresh;
  - reviewing helper output;
  - deciding and applying any Bear/Base/Bull assumption changes;
  - computing and applying alert changes;
  - updating state and writing the email.

## Step 1: Decide what to refresh (you)
Let TODAY = `date +%F`. You were only started because the precheck found something; its **brief is at the end of this prompt** (also `logs/precheck_<TODAY>.json` and `logs/screen_<TODAY>.json`).
- The precheck has already fetched every price, listed SEC filings since each `model_date`, and run a Sonnet news screen. **Do not re-fetch prices or re-search unflagged stocks.**
- **Full refresh** of all stocks if the brief says mode `full`.
- Otherwise, a **targeted refresh**. For each stock the brief flags, decide whether it qualifies:
  1. new quarterly/half-year/annual results, a trading update, or changed guidance after its `model_date` (a stock with `screen_skip` has only the monthly refresh);
  2. the latest close is more than 15% away from `price_at_model`;
  3. a thesis-changing event: a lease or licensing deal, a financing or equity raise, a customer loss, M&A.

  Verify news flags (`possible`/`likely`) and SEC filings with at most 2 searches or fetches per flagged stock. A price move or a results filing qualifies without further checking.
- If the brief lists precheck errors for a stock, check that stock yourself with the fallback below.
- **Fallback, only if the brief says PRECHECK FAILED:** check every stock yourself: WebSearch "<name> results <month year>" and company IR news for criteria 1 and 3, and the latest close for criterion 2 (Yahoo: `curl -s -A 'Mozilla/5.0' 'https://query1.finance.yahoo.com/v8/finance/chart/<yahoo>?range=5d&interval=1d'`). Use mode `full` if TODAY is the first Monday of the month or `last_full_refresh` is more than 35 days ago.
- Then choose second opinions (Step 1b). The brief lists which are due; add any major thesis event you confirmed.
- If no stock qualifies for a refresh **and** no second opinion is due: update `last_weekly_run`, append one line to `logs/history.md` saying why the flags did not qualify, write **no email**, and stop.

## Step 1b: Choose second opinions (you)
A second opinion is an independent rebuild with the DCF skill, used to catch a thesis that the routine refreshes keep anchoring to. Pick at most **2 stocks per run**:
1. First, any stock where you found a **major thesis event** in Step 1 (a results miss or guidance cut that changes the story, a financing or equity raise, M&A, a big customer or contract loss or win). These may take the run up to 3.
2. Then fill up to 2 with stocks whose `second_opinion.date` is missing or more than 90 days before TODAY, oldest first (missing counts as oldest; break ties by watchlist order).
3. Never choose a stock with `second_opinion_skip`.


## Step 2: Delegate to helpers (parallel)
1. For each selected stock, launch one helper, all in a single message.
   - Prompt: the full contents of HELPER.md with {TICKER}, {NAME} and {TODAY} filled in.
   - Also include the stock's watchlist entry (as JSON) and, from Step 1, why the stock was selected and any news you found.
   - In the same message, launch one second-opinion helper per stock from Step 1b. Prompt: SECOND_OPINION.md with {TICKER}, {NAME} and {TODAY} filled in, plus the stock's reporting/trading currency. Give it **nothing else** from the watchlist or the models.
2. Wait for all helpers. Parse each JSON result. If a helper failed or returned unusable output, retry that stock ONCE with a new helper. If it still fails, mark it FAILED.

## Step 3: Review and decide assumptions (you)
For each OK stock:
1. Sanity-check the `input_changes`: units, currency, share-count scale, period (quarter vs LTM), and stale sources.
   - Recompute one or two key figures yourself (e.g. net debt, market cap = price × shares) from the cited sources.
   - Check engine-option consistency when present: keep `kd_spread`, fixed `wacc["we"]`, and `term_norm` unchanged unless evidence justifies a change; confirm `bs_date` (or any `"Est. ... FCF"` bridge line) matches the balance-sheet date, and that every temporary bridge line (estimated cash flow, recent buybacks, dividends, offerings) is listed in `model_checks.json` with the period it covers; when you load a newer balance sheet, remove or shorten those lines and their entries together, and update an `accepted` difference there only when you can explain it; and verify `claims` / `nol_start` balances against the latest filing. A gap reported by `forecast_checks.py` is a reason to check an assumption, never a reason to move it towards the analysts by itself.
   - Do a deeper personal check when: the stock had new results; the Base value moved more than 20%; or the helper listed concerns.
2. Decide on `proposed_assumption_changes`:
   - Accept only changes supported by reported results or guidance.
   - Keep the methodology and the scenario logic: Bear = adverse, Base = most likely/guidance-anchored, Bull = favourable.
   - If you change assumptions, edit that stock's builder file yourself, with a note citing the evidence and date. Then rebuild, recalculate, re-run the quality gates and re-read Bear/Base/Bull.
3. Make sure the stock's dated summary `.md` exists in its folder, in the same style as the existing summaries. Write or update it with the final values and what changed.

## Step 3b: Compare second opinions (you)
For each second opinion that returned OK:
1. First check it for mechanical errors, as you do for helper inputs: share count and units, ADR ratio, currency, net debt sign, period. A big gap caused by a mistake is not a finding. If it is unusable, record it as FAILED with the reason.
2. Compute `diff_pct` = second-opinion Base ÷ current Base − 1 (if the current Base is 0, compare Bull values instead and say so).
3. Compare the assumptions side by side (projection years, revenue growth, terminal margin, WACC, terminal growth/exit multiple, net debt, shares) and name the 2-3 that explain most of the gap.
4. If |diff_pct| > 20%: write **suggested** assumption changes for the main model, each with the evidence from the second opinion. They are for the owner to approve. **Never apply them yourself**, and never change the main model, alerts or risk notes because of a second opinion.
5. Save `second_opinion` in the stock's watchlist entry: `{"date", "bear", "base", "bull", "diff_pct", "model_file", "status"}`. Record FAILED attempts too (with `date`), so the stock moves to the back of the queue.

## Step 3c: Cross-checks with other valuation methods (you)
`crosscheck/configs/<TICKER>.json` holds a multi-method config (total-payout or dividend DDM + peer trading multiples) for the stocks where those methods fit. The runner `crosscheck/run_crosscheck.py` injects the latest close and the stock's current DCF Bear/Base/Bull from watchlist.json, builds `<folder>/<TICKER>_CrossCheck_<TODAY>.xlsx`, recalculates it, and writes a `cross_check` entry into watchlist.json (other-method Bear/Base/Bull, `gap_vs_dcf`, `flag` when |gap| > 20%).
1. Run it **after** Steps 3 and 3b and after you have written the final DCF values for refreshed stocks into watchlist.json (otherwise it compares against the old DCF):
   - on a **full** refresh: `python3 crosscheck/run_crosscheck.py` (all configs);
   - on a targeted refresh: `python3 crosscheck/run_crosscheck.py <TICKER ...>` for the refreshed stocks that have a config. Skip this step if none do.
2. Keep the configs' facts current: when a helper's `input_changes` updated a stock's diluted shares, net debt or bridge items, apply the same figures to its crosscheck config (with a `_src` citing the same source) before running. Configs with `sync_with_model` read net debt, other claims, the risk-free rate and FX from the DCF config themselves: do not type those. If the stock had new results, also update the DDM `d0`/`buyback_ps` and the multiples' forward metrics from the same results/guidance, with sources. Peer multiple ranges: refresh only on full refreshes (at most 2 searches per stock).
3. Never change a DCF, trigger, alert or risk note because of a cross-check. If a stock is flagged (gap > 20%), name the 1-2 inputs that drive the gap (e.g. terminal growth, peer multiple level, payout normalisation) and, if you think the DCF is wrong, write **suggested** changes for the owner, marked "for your approval, not applied".
4. A FAILED cross-check is not a run failure: record it in the email and continue. The runner keeps the last good result in watchlist.json.

## Step 4: Update price alerts automatically (you)
For each successfully refreshed stock:
1. Compute `new_trigger` from `trigger_rule`, times `regime.trigger_multiplier`, then apply `rounding` (all in watchlist.json).
   - If `trigger_rule` starts with `owner-fixed`, the owner set that trigger by hand: never move it and skip the rest of this step for that stock. If the refreshed values make it look out of line, mention that in the email as a suggestion for the owner.
2. If `new_trigger` differs from `current_trigger` by more than 2%, update routine `alert_id`:
   - load RemoteTrigger via ToolSearch and `get` the routine;
   - in its prompt text, replace the old trigger everywhere: the name, the task line, the decision lines and the email subject/body (e.g. `$93.79`, `93.79`, `EUR 75.00`, `JPY 6,000`, `6000`);
   - replace the model context line(s) with the new Bear/Base/Bull values, the new model filename, the new model date and the price at that date;
   - send `update` with the full `job_config` (same environment_id, model, allowed_tools and sources; events with a NEW lowercase uuid4 and `"message": {"role": "user", "content": <new prompt>}`). Keep `mcp_connections` unchanged and set `name` to show the new trigger;
   - `get` again and verify the prompt contains the new trigger. If it doesn't, mark ALERT-UPDATE-FAILED.
   - If the `update` call is refused because it needs approval (headless runs usually cannot change routines), do not retry. Leave `current_trigger` at the live value and write the new value to `pending_trigger` in watchlist.json. Put an "ACTION NEEDED: ALERT UPDATES PENDING" section at the top of the email listing ticker, live trigger, new trigger and rule, and say whether each one is near the current price. The owner applies these in an interactive session ("apply the pending triggers"), which moves `pending_trigger` into `current_trigger`.
   - At the start of Step 4, if a stock still has a `pending_trigger` from an earlier run, recompute it, try again, and keep it pending if the update is refused again.
3. If the new trigger is at or above the current price, still update it, but flag it in the email: the alert will fire at the next close.

## Step 5: Save state and report (you)
1. Update watchlist.json:
   - for each refreshed stock: `model_date`, `price_at_model`, `bear`/`base`/`bull` and `current_trigger`;
   - `last_weekly_run`, and `last_full_refresh` if this was a full refresh;
   - keep every `risk_note` (owner-approved; the dashboard shows those stocks in red). Never add or remove one. If a refresh changes a figure quoted in a note (e.g. a bear-case %), update that figure only, and mention it in the email.
2. Append a dated entry to `logs/history.md` listing each cross-check (other-methods base, gap, flag, status), each second opinion (current → second-opinion Base, diff_pct, status) and each stock: old → new Base value, old → new trigger, status, and which assumption changes you accepted or rejected.
3. If at least one stock was refreshed **or** a second opinion ran, write the email to `outbox/email_<TODAY>.txt` (if that exists, add `_<HHMM>`). Do not try to send it.
   - Line 1: `To: <owner_email>`; line 2: `Subject: ...`; line 3 empty; the body starts on line 4.
   - Subject: `Valuation update TODAY: <n> refreshed`, plus `, <k> alerts moved`, `, <m> second opinions` and `, <j> cross-check flags` when relevant.
   - Body (plain text):
     - why each stock was refreshed;
     - a table of old → new Bear/Base/Bull, price, upside vs price, and old → new trigger;
     - 2-4 bullets per stock on what changed, including accepted assumption changes and evidence;
     - a **Second opinions** section, per stock: current vs second-opinion Bear/Base/Bull, `diff_pct`, the assumptions that explain the gap, and any suggested changes clearly marked "for your approval, not applied";
     - a **Cross-checks** section when Step 3c ran: per stock, DCF base vs other-methods Bear/Base/Bull, per-method base values, gap %, flags with their drivers, and any suggested DCF changes marked "for your approval, not applied";
     - FAILED items;
     - file paths of the new models.
   - End with "This is an automated model update, not investment advice."
