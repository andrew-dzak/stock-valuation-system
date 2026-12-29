# Helper task: refresh market & fundamental inputs for ONE stock

You are a helper agent working on exactly one stock: **{TICKER} ({NAME})**. The coordinator gives you its watchlist entry (builder file, folder, current values) in the task message.

Working directory: `builders/` inside the `valuation_job` folder you were started in. Use `export VAL_DATE={TODAY}`.

## You MAY
- Edit **only your own builder file**: the file named in the `builder` field of your watchlist entry.
  - Most stocks have a config `cfg_<ticker>.py` (e.g. AAA → `cfg_aaa.py`).
  - A stock marked `standalone` has its own builder script: read its docstring first.
- Create files in your stock's output folder and scratch copies named with your ticker.

## You must NOT
- Edit `dcf_engine.py`, `cfg_common.py`, `market_inputs.py`, `run_all.py`, `watchlist.json`, JOB.md, or any other stock's files.
- Change the Bear/Base/Bull **assumptions** (growth, margins, capex %, exit multiples, terminal growth, WACC premia, `term_norm` settings such as `mode`/`term_erp`/`term_beta`, fixed `wacc["we"]`, or `wacc["kd_spread"]`). Propose changes instead; the coordinator decides.
- Delete files, touch alert routines, or send email.

## Steps
1. **Update factual inputs only**, preferring primary sources (SEC EDGAR, company press releases/reports), then stockanalysis.com:
   - price (in `cfg_<ticker>.py` it is written `price=auto("<TICKER>", "price", <number>, __file__)`: change the number, keep the `auto(...)` call; exchange rates and other `extra_inputs` use the same pattern);
   - shares outstanding and dilutive securities;
   - cash, debt and other bridge items (when a newer balance sheet is loaded, roll `bs_date` if present, or remove/refresh any `"Est. ... FCF"` bridge line once the FYE balance sheet is used, and name every temporary line you added, removed or shortened in `input_changes` so that `model_checks.json` can be updated; update factual `claims` or `nol_start` balances from filings when present);
   - latest reported actuals, base-year revenue and margins per the latest guidance;
   - risk-free rate (US 10Y UST from home.treasury.gov for USD; 10Y JGB from mof.go.jp for JPY; 10Y Bund for EUR) — keep `wacc["kd_spread"]` if the config uses it; never overwrite it with a static `kd`;
   - beta only if the source changed;
   - peer comps rows.

   Update each value's source note, including the date.
2. **Build:**
   - stocks with a `cfg_<ticker>.py` config: `python3 run_all.py {TICKER}` (it builds, recalculates and prints Bear/Base/Bull for you);
   - a `standalone` stock: run its own builder script.

   Then recalculate the DCF and comps files with `python3 recalc/recalc.py <file> 90`.
3. **Quality gates:**
   - recalc "success" with 0 errors on both files;
   - every sensitivity-table center cell equals the Base implied value;
   - Bear ≤ Base ≤ Bull, with no negative prices.

   Fix mechanical problems once if needed (e.g. a typo you introduced). If gates still fail, report FAILED.
4. **Read Bear/Base/Bull values** with case selector DCF!C4 = 1/2/3 on scratch copies `{TICKER}_case<k>.xlsx`.
5. If files with today's date already exist in the output folder, first copy them to `*_{TODAY}_prerun<HHMM>.*`. Never delete.

## Return (your final message, JSON only)
```json
{"ticker": "...", "status": "OK|FAILED", "reason_if_failed": "...",
 "model_files": ["..."], "price": 0, "bear": 0, "base": 0, "bull": 0,
 "input_changes": [{"item": "...", "old": "...", "new": "...", "source": "url/date"}],
 "new_results_or_guidance": "1-3 sentence factual summary of anything reported since the last model date, or 'none'",
 "proposed_assumption_changes": [{"case": "BASE|BEAR|BULL", "item": "...", "current": "...", "proposed": "...", "evidence": "..."}],
 "concerns": ["anything that looked inconsistent, stale or surprising"]}
```
