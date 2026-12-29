---
name: multi-method-valuation
description: Values a stock with the methods that complement a DCF — Dividend Discount Model (DDM, including total-payout DDM with buybacks), Residual Income Model (RIM), Sum-of-the-Parts (SOTP), Trading Multiples (P/E, EV/EBITDA, FCF yield) and Precedent Transactions — and combines them (plus any DCF or trading-comps values you already have) into one Excel workbook with Bear/Base/Bull cases, live formulas, sourced inputs, sensitivity tables and a football-field chart. Use this whenever someone wants to triangulate or cross-check a valuation, asks for a DDM / dividend discount / Gordon growth model, a residual income or excess-return model, a sum-of-the-parts or break-up valuation (including "is X worth more than its share price if you add up its businesses?"), precedent / M&A transaction multiples or a takeover value, a football field, or "what is this stock worth using more than one method" — including for banks, insurers, utilities, REIT-like dividend payers and conglomerates where a plain DCF is a poor fit.
---

# Multi-Method Valuation

A DCF tells you what a company should be worth from its cash flows. This skill adds the other lenses
analysts use to check that answer:

| Method | Answers | Fits best |
|---|---|---|
| **DDM** | What are the dividends I will actually receive worth? | Mature, steady dividend payers (utilities, staples, banks, insurers) |
| **RIM** | What is book value plus the value of returns above the cost of equity? | Banks and insurers (FCF is ill-defined), non-payers with meaningful book value |
| **SOTP** | What is each division worth on its own? | Conglomerates and companies with segments that deserve very different multiples |
| **Trading multiples** | What does the market pay for similar companies today? | Almost every profitable company; the quickest market reality check |
| **Precedent transactions** | What would a buyer pay for the whole company? | Any company with a set of comparable M&A deals; gives a control value, not a trading value |

DCF and trading-comps values from other work (for example the `dcf-model` / `comps-analysis` skills)
can be added as external values so everything lands on one football field.

The heavy lifting is done by `scripts/build_valuation.py`, which turns a JSON config into a formatted,
formula-driven workbook. Your job is the judgment: choosing methods, gathering sourced inputs, setting
sensible cases, and explaining the result. That split exists because spreadsheet layout is easy to get
subtly wrong by hand (row references drift, a hard-coded number sneaks in), while the script produces
the same audited structure every time.

## Workflow

Work in stages and show the user each one before moving on. A wrong input found after the football
field is drawn means redoing everything, and the user often knows things (a special dividend, a pending
disposal) that change the inputs.

### 1. Pick the methods that fit, and say why

Read `references/methods.md` for the fit rules, then tell the user which methods you plan to use and
which you are skipping. Applying every method to every company produces nonsense: a DDM for a company
that pays no dividend is worth zero by construction, and an SOTP for a single-segment business is just
a comps valuation with extra steps. Typical picks:

- Bank / insurer: RIM + DDM + multiples (P/E, P/B) (+ precedents if consolidation is active)
- Utility, consumer staple, mature industrial paying a steady dividend: DDM + multiples (+ precedents, DCF)
- Conglomerate / multi-segment: SOTP + multiples + precedents (+ DCF)
- Profitable company with no dividend: multiples + precedents; lean on DCF
- Pre-profit company: little here fits; say so and rely on DCF / EV-to-revenue multiples

**Buybacks change the DDM.** Many mature companies return as much through buybacks as through
dividends (large US banks, Apple). A dividends-only DDM then undervalues them badly. When
buybacks are a steady, material share of payouts (roughly >25% of distributions over several years),
set `buyback_ps` so the model becomes a total-payout DDM, and say so. Do not build a second workbook to
get the other variant: if the contrast is useful, quote the dividends-only figure in your summary.

### 2. Gather inputs, each with a source

Use whatever data access exists (financial-data MCP servers first, then filings such as 10-K/10-Q/annual
reports and earnings releases, then reputable web sources, then the user). Every number you enter
needs a short source string; the script turns it into a cell comment and warns about any input
without one. Use the format `Source: <document>, <date>, <reference/URL>` for data and
`Assumption: <reasoning>` for judgment calls.

Things that commonly go wrong and are worth double-checking:
- **Dividend per share**: use the regular annual run-rate; strip special dividends.
- **Book value per share**: use common equity (exclude preferred stock and minority interests) over
  diluted shares. For banks, tangible book (excluding goodwill) is a sensible alternative; state which.
- **Net debt and other deductions**: SOTP and precedents produce enterprise values, so the bridge to
  equity matters. Include minorities, preferred stock and large pension deficits in `other_deductions`.
- **Precedent deals**: the multiple must use the same metric for deal and target (LTM EBITDA vs LTM
  EBITDA). Exclude deals from very different market regimes or with distressed or synergy-heavy
  pricing (set `include: 0` with a note) rather than deleting them, so the user sees the choice.

If you cannot find a figure from a dated source, say so plainly and mark it `Assumption:` with how you
estimated it. Never enter a made-up number labelled as data (a "placeholder" share price looks real
in the finished workbook). Prefer the latest filing over memory, especially for companies that have
recently restructured, spun off units or done large buybacks.

Show the user the raw inputs (price, shares, net debt, cost of equity inputs, D0 / BV0, segment
metrics, deal list) and get a nod before building.

### 3. Set Bear / Base / Bull cases

Each method shows all three cases side by side. Base should reflect consensus or management guidance;
bear and bull should be plausible, not extreme. Guard rails:
- Terminal dividend growth: roughly 0–3%, and always below the cost of equity (the script refuses otherwise).
- RIM terminal growth of residual income: 0% or negative unless the company has a durable moat;
  excess returns usually fade as competition catches up.
- ROE paths: anchor on the 3–5 year history; a bank earning 10% does not jump to 18% without a reason.
- SOTP multiples: from listed peers of each segment; add a conglomerate discount (often 10–20%) unless
  there is a catalyst to unlock it (spin-off, sale).
- Trading multiples: bear / base / bull = low end / median / high end of the current peer range.
  Use forward (NTM / next fiscal year) metrics and per-share values in the valuation currency
  (convert ADS ratios and FX before entering them).
- Precedents: bear / base / bull = 25th percentile / median / 75th percentile multiple, computed live.

### 4. Write the config and build

Copy `assets/example_config.json` as a starting point (it shows every field for a fictional company)
and read `references/config_schema.md` for field meanings. Omit any method section you are not using.
Then run:

```bash
python3 <skill-dir>/scripts/build_valuation.py config.json <TICKER>_MultiMethod_Valuation_<date>.xlsx > meta.json
python3 <skill-dir>/scripts/recalc_check.py <TICKER>_MultiMethod_Valuation_<date>.xlsx 90 meta.json
```

`recalc_check.py` recalculates in headless LibreOffice and reports formula errors, the football-field
table, and whether each sensitivity table's centre cell equals its base case. Fix the config and
rebuild until status is `success`, there are no source warnings, and every sensitivity check matches.
The sensitivity axes are formulas centred on the model's own base-case cells, so they stay correct when
the user later edits an input in Excel.
If LibreOffice is not installed, say so; the workbook still calculates when opened in Excel.

### 5. Sanity-check before presenting

Look at the numbers as an analyst would, not just for errors:
- DDM terminal value usually makes up 60–85% of the value. If the value is far below the price for a
  stock everyone owns for its yield, check D0 and the cost of equity.
- RIM implied price/book should line up with ROE vs cost of equity: ROE > Ke means P/B > 1.
- SOTP: does the sum of segment EVs roughly match the market EV? A gap of more than ~30% needs an explanation.
- Precedents should normally sit above trading value (control premium of ~20–40%).
- Methods that disagree wildly are a finding, not a bug: explain which you trust and why, and adjust
  the weights on the Football Field sheet (weight 0 removes a method from the blend).

### 6. Present

Give the user the file path and a short summary: a table of bear / base / bull per method, the
weighted value versus the current price, which methods carry the most weight and why, and the two or
three assumptions that move the answer most (point them to the sensitivity tables). Mention that
precedent values are control values (what an acquirer pays), not where the stock should trade.

## Workbook layout (what the script produces)

- **Inputs**: market data, net debt bridge, CAPM cost of equity with per-case adjustments, external values
- **Football Field**: value by method and case, editable weights, weighted value, range chart
- **DDM**: multi-stage dividend (or dividend + buyback) projection + Gordon terminal value per case, Ke × g sensitivity (5×5)
- **RIM**: book-value roll-forward, residual income, terminal value per case, Ke × g sensitivity (5×5)
- **SOTP**: segment EVs (metric × multiple, or direct values from separate models), bridge, discount
- **Multiples**: per-share values from P/E, EV/EBITDA, FCF yield or any other peer multiple, averaged
- **Precedents**: deal table with include flags, quartile statistics, implied control value

Formatting follows banking conventions: blue = hard-coded input (with a source comment), black = formula,
green = link to another sheet, medium-blue fill = key outputs and the base case in sensitivity tables.

## Requirements

Python 3 with `openpyxl`; LibreOffice (`soffice`) for the recalculation check.
