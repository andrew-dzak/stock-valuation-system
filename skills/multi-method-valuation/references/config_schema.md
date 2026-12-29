# Config file format (input to build_valuation.py)

A JSON object. Include only the method sections you use. `assets/example_config.json` shows every field.
Rates are decimals (0.055 = 5.5%). Money amounts are in `units` (default millions); per-share amounts are in currency.
Every `*_src` field becomes a cell comment, so use the forms `Source: <doc>, <date>, <ref>` or `Assumption: <why>`.

## Top level
| Field | Required | Meaning |
|---|---|---|
| company, ticker, date | yes | Name, ticker and valuation date (YYYY-MM-DD) |
| currency, currency_symbol, units | no | Defaults: "USD", "$", "millions" |
| market | yes | See below |
| cost_of_equity | for ddm/rim | See below |
| ddm, rim, sotp, multiples, precedents | at least one (or external_values) | Method sections |
| external_values | no | `{"<method name>": {"bear":x,"base":y,"bull":z,"src":"..."}}`, with values per share from other models |
| weights | no | Blend weights by key: `ddm`, `rim`, `sotp`, `mult`, `prec`, or an external value's name. Default 1 (0.5 for prec) |

## market
`price`, `shares` (diluted, millions), `net_debt` (debt − cash; negative = net cash), and `other_deductions`
(minorities, preferred stock, pension deficit). Each has a `_src` field.

## cost_of_equity
- `rf`, `beta`, `erp`, each with a `_src` field.
- Ke = rf + beta × erp.
- `case_adjustment`: `{"bear":0.01,"base":0,"bull":-0.005}` is added to Ke for each case (that is also the default).
- `case_adjustment_src`: the reasoning for the adjustment.

## ddm
| Field | Meaning |
|---|---|
| d0, d0_src | Last full-year regular dividend per share |
| buyback_ps, buyback_ps_src | Optional. Last full-year buybacks per share. If above 0, the model becomes a total-payout DDM (D0 = d0 + buyback_ps) |
| growth | `{"bear":[...],"base":[...],"bull":[...]}`, dividend growth per projection year. All three lists must be the same length (that length sets the number of years, usually 5–10) |
| growth_src | A string, or `{"bear":..,"base":..,"bull":..}` |
| terminal_growth, terminal_growth_src | `{"bear","base","bull"}`. Each must be below that case's Ke |

## rim
| Field | Meaning |
|---|---|
| bv0, bv0_src | Book value per share today (common equity / diluted shares; say if it is tangible book) |
| roe | `{"bear":[...],...}`, ROE on opening book for each year |
| payout | `{"bear":[...],...}`, distributions (dividends + buybacks) as a share of EPS |
| roe_src, payout_src | Sources |
| terminal_growth, terminal_growth_src | Growth of residual income after the last year; ≤ 0 means fading |

## sotp
`segments`: a list. Each segment is one of two forms:
- **Multiple-based:** `name`, `metric_label`, `metric`, `metric_src`, `multiples` `{"bear","base","bull"}`, `multiples_src`, and optionally `method` (a note).
- **Direct value:** `name`, `values` `{"bear","base","bull"}` (EV in units), `values_src`, and optionally `metric_label` and `method`. Use this for a segment with its own DCF, a NAV, or the market value of a listed stake.

Corporate costs: a multiple-based segment with a negative `metric`.

`discount` `{"bear","base","bull"}` and `discount_src`: the conglomerate discount on equity value.

## multiples
`rows`: a list. Each row has:
- `name`, e.g. "Forward P/E"
- `basis`: `"equity"` (metric is per share, so value = metric × multiple) or `"ev"` (metric is in units, so value = (metric × multiple − net debt − other deductions) / shares)
- `metric_label`, `metric`, `metric_src`
- `multiples` `{"bear","base","bull"}` and `multiples_src` (name the peer set here)
- optional `note`

The method value is the average across rows.

## precedents
| Field | Meaning |
|---|---|
| metric_label | e.g. "LTM EBITDA". It must match the deals' metric |
| target_metric, target_metric_src | The target company's value of that metric |
| deals | A list of deals. Each has `target`, `acquirer`, `date`, `ev`, `metric`, `src`, plus optional `include` (1/0, default 1) and `note` |
