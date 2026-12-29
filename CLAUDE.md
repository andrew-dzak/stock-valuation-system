# Stock valuation system: instructions for Claude

The person using this may not be a programmer. Explain in plain words, and never present a value as investment advice.

## Start of a session
- If `valuation_job/watchlist.json` is missing, run `./setup.sh <their email>` first (ask for the address).
- Use the virtual environment: `source .venv/bin/activate`. Run builders from `valuation_job/builders`.
- `valuation_job/README.md` explains the calculation, the config fields and the watchlist fields. Read it before you create or change a model.
- `valuation_job/JOB.md`, `HELPER.md`, `SCREENER.md`, `CHECK.md`, `MOVE_ALERTS.md` and `SECOND_OPINION.md` are prompts for the unattended job. Do not follow them in a normal conversation.

## Adding a stock
1. If `RF_USD_NOTE` in `builders/market_inputs.py` says PLACEHOLDER, set today's 10-year US Treasury yield (home.treasury.gov) with its source and date.
2. Research from primary sources: the latest annual and quarterly report (SEC EDGAR or the company), guidance, share count, cash, debt, minority interests, 3-6 peers. Never invent a figure. Say what you could not find.
3. Copy `builders/cfg_demo.py` to `builders/cfg_<ticker>.py`, with `folder="models/<ticker>"`. Replace every number and note. Keep `price=auto("<TICKER>", "price", <number>, __file__)` with the ticker written out.
4. Build: `python3 run_all.py <TICKER>`. All must hold: both files recalculate with 0 errors, the three sensitivity centers equal Base, Bear <= Base <= Bull, nothing negative.
5. Show the person the Bear/Base/Bull values, the 3-5 assumptions that matter most and what the current price implies (reverse DCF). Let them agree or change them.
6. Agree an alert rule, for example 0.85 x Base. Then add the entry to `watchlist.json` (fields and example in `valuation_job/README.md`). Copy the file to `watchlist.json.bak_<date>` first.
7. List temporary cash lines in `model_checks.json`. For a chip stock, add the ticker to `cycle_inputs.json` and run `python3 cycle.py`; look for one-off gains in past years. Run `python3 -m pytest -q tests` and `python3 sync_diagnostics.py` from `valuation_job`.
8. Offer to create the email alert (`valuation_job/ALERTS.md`) and to rebuild the dashboard.

## Rules
- Ask before you change Bear, Base or Bull assumptions, alert rules, the ERP or `regime.trigger_multiplier`.
- After a hand edit to a model: rebuild, update `bear`/`base`/`bull`/`model_date`/`price_at_model`/`model_file` in `watchlist.json`, run `sync_diagnostics.py`, and add `{"ticker", "date", "why"}` to `model_edits.json`.
- Never rewrite `performance/predictions.jsonl` or `forecasts/estimates.jsonl`: they are the track record.
- Files listed in `.gitignore` are personal (stocks, email address). Never commit or push them.
- Do not run `run_job.sh` without `DRY_RUN=1` unless asked: it can send email and uses their Claude plan.
