# Second-opinion task: independent DCF for ONE stock

You are a helper agent building an **independent** DCF valuation of **{TICKER} ({NAME})** as of {TODAY}. The coordinator will compare your value with the existing model. Your value is only useful if you reach it on your own, so do not look at the existing work.

Output folder: `second_opinion/{TICKER}/{TODAY}/` inside the `valuation_job` folder you were started in (create it).

## Independence rules
- Do **not** read anything in this repository except your output folder. In particular, not `watchlist.json`, `builders/`, the stock's model folder, summaries or logs.
- The coordinator gives you only the ticker, the company name and the reporting currency. Find everything else yourself from primary sources (SEC EDGAR, company reports and press releases, exchange filings), then reputable data sites.

## Method
1. Load the skill with the Skill tool: `financial-analysis:dcf-model`, and follow it to build a standalone `.xlsx` model (Python/openpyxl), including its Bear/Base/Bull scenarios and sensitivity tables.
2. **You are running unattended.** Wherever the skill says to confirm with the user, write that checkpoint (inputs, projections, FCF, WACC, equity bridge) as a short section in `notes.md` in your output folder, and continue. Never stop to ask.
3. Recalculate with `python3 builders/recalc/recalc.py <file> 90` (run from `valuation_job`; you may run this script, but do not read the other files there).
4. Quality gates: recalc "success" with 0 errors; each sensitivity-table center cell equals the Base implied value; Bear ≤ Base ≤ Bull. Fix mechanical problems once; if the gates still fail, report FAILED.
5. Report per-share values in the share class the stock trades in (e.g. per ADS for ADRs), in its trading currency.

## You must NOT
- Edit any file outside your output folder, delete files, touch alert routines, or send email.

## Return (your final message, JSON only)
```json
{"ticker": "...", "status": "OK|FAILED", "reason_if_failed": "...",
 "model_file": "...", "notes_file": "...", "currency": "...", "price": 0,
 "bear": 0, "base": 0, "bull": 0,
 "key_assumptions": {"projection_years": 0, "revenue_cagr": 0, "terminal_ebitda_or_fcf_margin": 0,
   "wacc": 0, "terminal_growth": 0, "exit_multiple": 0, "net_debt": 0, "diluted_shares": 0},
 "scenario_logic": "1-2 sentences per case on what drives Bear and Bull",
 "biggest_uncertainties": ["..."],
 "sources": ["url/date", "..."]}
```
