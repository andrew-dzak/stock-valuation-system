# How the valuations work

Reference for the calculation, the config files and the watchlist. Installation and daily use are in the main `README.md`.

```
builders/cfg_<ticker>.py    inputs and Bear/Base/Bull assumptions for one stock
builders/run_all.py         builds with dcf_engine.py, recalculates, prints the 3 cases
../models/<ticker>/         <TICKER>_DCF_Model_<date>.xlsx and <TICKER>_Comps_<date>.xlsx
watchlist.json              values, alert trigger, model date
cloud alert routine         emails when the close is at or below the trigger (ALERTS.md)
```

## How a valuation is calculated

The shared engine is `builders/dcf_engine.py`. It writes an Excel workbook with live formulas, so any input can be changed in Excel. `DCF!C4` selects the case (1 = Bear, 2 = Base, 3 = Bull).

1. **Projections.** 5 or 10 years of revenue, gross margin, four operating-cost lines, D&A, capex and working capital, separately for each case. Gross margin and operating costs exclude D&A.
2. **Free cash flow** = EBIT - tax + D&A - capex - change in working capital. Tax is never negative, and past tax losses are not credited unless `nol_start` is set (3-row NOL carryforward schedule, default 80% EBIT cap). Stock-based compensation is treated as a cost and is not added back.
3. **WACC.** Cost of equity = risk-free rate + beta x equity risk premium. It is weighted with after-tax debt at market values (or fixed `wacc["we"]`), then the case's premium or discount is added. Cost of debt is static `kd` or dynamic `rf + kd_spread` (`wacc["kd_spread"]`).
4. **Discounting.** Mid-year periods, counted from the valuation date and clamped at `>= 0`. When `bs_date` is set past `base_fye`, Year-1 FCF is prorated to the remaining fraction of the year.
5. **Terminal value.** A 50/50 blend of perpetuity growth and an exit EV/EBITDA multiple. With `term_norm`, the perpetuity formula uses steady-state reinvestment (`capex`/`da`/`mid`/explicit, normalized `ΔNWC`) and an optional mature terminal WACC (`term_erp` / `term_beta`). The workbook also shows the price under each method alone.
6. **Equity value** = enterprise value + net cash (the "bridge"), never below zero or the wind-down floor.
7. **Value per share** = equity value / fully diluted shares.

The workbook also has an end-of-projection price outlook, a **Reverse DCF** block (market-implied CAGR/scale and EBIT margin shift at Base assumptions), a **Quality & Value-Trap Scorecard** (net debt/EBITDA, interest coverage, Y1–3 FCF/EBITDA conversion, perp/exit spread, rating/flags), and three sensitivity tables: WACC vs terminal growth, revenue vs EBIT margin, and beta vs risk-free rate.

- **Chip-cycle check** (`cycle.py`), optional: list your chip stocks in `cycle_inputs.json`. It compares the Base case's last-year EBITDA margin with the median of up to 12 reported years, and revalues Base at that normal margin. 10 points or more above normal is marked high; under 6 years gives no verdict (non-US stocks without SEC filings usually have only 4). A warning only: it never changes values, triggers or alerts. A company whose business really changed also looks high. One-off gains, such as a merger break-up fee, belong in `one_off` with their source.
- **Margin swing** (`margin_swing` in `builders/diagnostics.py`): how far the Base value moves when margins are 2 points lower or higher in every forecast year, shown on the dashboard cards and in the email. 20% or more is marked fragile. A warning only: it never changes values, triggers or alerts. Not shown when Base is 0 or rests on a wind-down floor.

The peer comps are a **cross-check only**. They do not feed the DCF value; exit multiples are assumptions set in each case.

`builders/market_inputs.py` holds `RF_USD` (10-year US Treasury) and `ERP`. The daily job updates `RF_USD` when the yield has moved more than 10bp.

## The config file

Start from `builders/cfg_demo.py`.

| Key | Meaning |
|---|---|
| `price` | Written as `auto("<TICKER>", "price", <number>, __file__)`. Keep the `auto(...)` call: the daily refresh uses it. |
| `shares`, `dilution` | Basic shares and dilutive securities, in millions |
| `bridge` | Rows of (label, $M, source note, is_debt). Enter debt as a positive number with `True`. |
| `base`, `base_fye`, `years` | Base-year figures, its end date, and the projection years |
| `rev_mode`, `opex_mode`, `capex_mode` | Revenue: `growth` or `abs` ($M). Opex and capex: `pct` of revenue or `abs`. |
| `wacc` | Beta and pre-tax cost of debt, with notes |
| `cases` | 13 assumptions each for BEAR, BASE and BULL, with a reason for every one |
| `peers`, `target_ltm` | Data for the comps workbook |

The 13 assumptions, in order: revenue, gross margin, four operating-cost lines, D&A, capex, working capital as % of revenue change, tax rate, WACC premium, terminal growth, exit EV/EBITDA.

Every input needs a source and date in its note. Mark judgement calls `ASSUMPTION` and estimates `ESTIMATE`.

Optional keys:

| Key | Purpose |
|---|---|
| `winddown` | Floor on equity value: what holders would get if the company stopped now |
| `capacity` | Links revenue, capex and D&A through GW of data-center power |
| `claims` | Warrants and convertibles that dilute only above a strike price (scalar `MIN` formula) |
| `case_haircut` | Percentage cut to equity value in one case |
| `wacc["we"]` | Fixed equity weight |
| `wacc["kd_spread"]` | Credit spread over `rf` (`kd = rf + spread`, moves in Sensitivity 3) |
| `bs_date` | Balance-sheet date; prorates Year-1 FCF (in today's value and the price outlook) and anchors discounting when `bs_date > base_fye` |
| `nol_start` | Opening NOL carryforward (3-row schedule capped at `nol_cap`, default 80% of EBIT; dynamic `Sens2_NOL` sheet in Sensitivity 2) |
| `term_norm` | Steady-state terminal reinvestment (`capex`/`da`/`mid`/explicit, normalized `ΔNWC`) and optional mature `term_erp` / `term_beta` for the perpetuity denominator |
| `currency_sym`, `money_unit`, `share_unit`, `ps_fmt`, `sh_fmt`, `split_ps_fmt`, `rf_label`, `subtitle_units` | Native currency & unit formatting |
| `rf`, `erp` | Override the shared market inputs |

## Building one stock

```bash
cd valuation_job/builders
python3 run_all.py DEMO                        # dated today
VAL_DATE=2026-12-25 python3 run_all.py DEMO    # dated explicitly
```

This overwrites files with the same date. It does not change `watchlist.json` or any alert. A build is good only if both workbooks recalculate with 0 errors, the center cell of every sensitivity table equals the Base value, and 0 <= Bear <= Base <= Bull.

## The watchlist entry

```json
{
 "ticker": "DEMO", "name": "Demo Widgets", "currency": "USD", "yahoo": "DEMO",
 "folder": "models/demo", "builder": "builders/cfg_demo.py",
 "model_file": "models/demo/DEMO_DCF_Model_2026-12-29.xlsx",
 "model_date": "2026-12-29", "price_at_model": 50.0, "bear": 28.0, "base": 44.55, "bull": 63.05,
 "alert_id": "", "current_trigger": 37.75, "trigger_rule": "0.85 * base", "rounding": "down to 0.25",
 "trigger_calc": {"kind": "mult", "of": "base", "k": 0.85, "step": 0.25, "mode": "down"},
 "next_report_hint": "Q4 results ~early Feb 2027"
}
```

| Optional field | Meaning |
|---|---|
| `risk_note` | Marks the stock as high risk on the dashboard, with this text |
| `tag` | Your own group name; each tag gets a dashboard tab |
| `edgar: false` | No SEC lookup (foreign stocks, or a ticker that a US company also uses) |
| `price_move` | Price change that causes a refresh, instead of 0.15 |
| `extra_inputs` | More daily quotes, e.g. `{"fx": "EURUSD=X"}`; the config reads them with `auto("<TICKER>", "fx", <number>, __file__)` |
| `sector_etf` | Fund to compare performance with, e.g. `XLP`; otherwise only the S&P 500 |
| `second_opinion_skip`, `screen_skip` | No independent rebuild; no daily news check |
| `standalone` | The stock has its own builder script instead of a config |
| `alert_paused` | Its alert routine is switched off: nothing to move |
| `asset_type: "etf"` | Shown as an ETF |

`trigger_calc` kinds, all rounded to `step` with `mode` `down` or `nearest` (and multiplied by `watchlist.json["regime"]["trigger_multiplier"]`, except `owner_fixed`):

| `kind` | Trigger |
|---|---|
| `mult` | `k` x bear, base or bull |
| `prob` | Weighted average of the three cases |
| `mid_fixed` | Midway between bear and a fixed price |
| `owner_fixed` | Set by hand, never moved by the job |

`"floor": "bear"` in `trigger_calc` keeps a trigger from going below the Bear value.

## The daily job (`run_job.sh`)

1. `precheck.py` fetches prices and new SEC filings, and Sonnet screens the news.
2. Each stock is routed:

| Situation | Handled by |
|---|---|
| Nothing new | Skipped |
| Price moved more than 15%, or the exchange rate more than 1% | Python rebuild with new market inputs only |
| Price move, `standalone` stock | Sonnet helper |
| Results, material filing, relevant news or a data error | Opus |
| Full refresh (first Monday of the month, or over 35 days since the last) | Opus, all stocks |

3. At most one second opinion a day, for a stock without one in the last 90 days. A gap above 20% goes to Opus.
4. Cross-checks and a Sonnet review of refreshed stocks. `model_checks.py` and `forecast_checks.py` add warnings to the summary and change nothing.
5. Alert changes above 2%, the summary email, the scorecard and the dashboard.

Python and the helpers never change Bear/Base/Bull assumptions. Opus may, based on reported results or guidance. Second opinions and cross-checks only produce suggestions.

Logs: `logs/daily_<date>_<time>.log`. `FORCE_TICKERS="AAA BBB" ./run_job.sh` forces a refresh.

## Cross-checks with other methods (optional)

Put a config in `crosscheck/configs/<TICKER>.json` (format: `../skills/multi-method-valuation/references/config_schema.md`, example in its `assets/`), then run `python3 crosscheck/run_crosscheck.py <TICKER>`.

## Modelling rules

- **Minority interests and other non-debt claims are negative lines with `False`.** Booked as debt they raise the debt weight, lower the WACC and hide part of the deduction.
- **US GAAP operating leases stay out of the bridge**, because rent is already in the costs. IFRS companies keep lease liabilities in debt.
- **Use a fixed equity weight (`wacc["we"]`) for highly indebted companies.** Otherwise a falling share price raises the weight of cheap debt and pushes the value up.
- **Cash earned between the balance-sheet date and the base-year end is not counted unless `bs_date` is set.** Add an estimated bridge line, list it in `model_checks.json`, and remove it when a newer balance sheet is loaded, or the cash is counted twice.
- **A free-cash-flow DCF understates property companies (REITs)** and does not fit banks and insurers. Use the multi-method skill for those.
- **Terminal value is often most of the result.** Check "Terminal value as % of EV" and the two single-method prices in the workbook.
- **Free data is indicative.** Yahoo is unofficial, so check important figures in the company's own reports.
