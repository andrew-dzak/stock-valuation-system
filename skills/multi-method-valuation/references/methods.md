# Choosing and applying each method

## Dividend Discount Model (DDM)

**Formula.** Value = Σ D_t / (1+Ke)^t for t = 1..N, plus TV / (1+Ke)^N, where
TV = D_N × (1+g) / (Ke − g) (Gordon growth). The script uses end-of-year discounting because
dividends are paid through the year but are conventionally modelled at year end.

**Use when:**
- the company has paid a regular dividend for years
- the payout ratio is stable (roughly 30–80%)
- dividends track earnings over time

**Skip when:**
- the company pays no dividend, or only a token one
- buybacks are a large share of distributions and you have not entered them (set `buyback_ps` to make it a total-payout DDM)
- the dividend is being cut or is uncovered by earnings

**Inputs:**
- D0: the last full-year regular DPS
- growth per year: tie it to EPS growth × payout stability
- terminal g: long-run nominal growth, ≤ the risk-free rate is a good ceiling

**Total-payout DDM:** set `buyback_ps` to the last full year's buybacks ÷ diluted shares. D0 becomes dividends +
buybacks per share, and growth should then track total distributions (roughly EPS growth when the
payout is stable). Use a normalised buyback level, not one unusually large year. This variant is close
to an equity cash-flow model, so it is less independent of a DCF than a dividends-only DDM.

**Pitfalls:** a small Ke − g spread blows up the value. Keep the spread ≥ ~3pp and read the sensitivity table.

## Residual Income Model (RIM)

**Formula.** Value = BV0 + Σ RI_t / (1+Ke)^t + PV(TV), where RI_t = EPS_t − Ke × BV_{t−1}. Book
value rolls forward: BV_t = BV_{t−1} + EPS_t − distributions_t (clean-surplus accounting).

**Use when:**
- the company is a bank, insurer, broker or asset-heavy lender, where cash flow is not separable from financing
- the company pays no dividend but has a meaningful book value
- you want a value anchored to the balance sheet, which is less terminal-value-dependent than a DDM

**Skip when:**
- book value is tiny or negative (big buybacks, asset-light software)
- book value is badly distorted by write-ups or intangible-heavy acquisitions, unless you switch to tangible book

**Inputs:**
- BV0: common equity / diluted shares
- ROE per year on opening book
- payout ratio: dividends + buybacks as a share of EPS
- terminal g of residual income: 0 = excess returns persist flat; negative = they fade

**Reading the result:**
- If ROE > Ke, the value is above book (P/B > 1).
- If ROE = Ke, the value equals book.
- If ROE < Ke, the value is below book. Banks trading below book are usually ones the market expects to earn less than their cost of equity.

## Sum-of-the-Parts (SOTP)

**Method.** Value each segment with the multiple (or model) that suits its industry, add them, subtract
capitalised corporate costs, net debt and other claims, then apply a conglomerate discount.

**Use when:**
- the company has two or more segments with clearly different growth or margin profiles, or peer groups
- the company holds listed stakes or real-estate portfolios
- the company is a potential break-up or spin-off candidate

**Skip when:** it is a single-segment business. The answer would just be trading comps.

**Inputs per segment:**
- a metric (EBITDA, EBIT, revenue, or a direct EV from its own DCF / NAV / market value of a stake)
- bear, base and bull multiples from that segment's listed peers

**Corporate costs:** enter unallocated costs as a negative metric times a multiple. That way they reduce EV just as a capitalised cost would.

**Discount:**
- 10–20% is typical.
- Use 0% in the bull case only if a separation catalyst is credible.

## Trading Multiples

**Method.** Per-share value = the company's metric × the multiple peers trade on today. Equity multiples
(P/E, P/B, P/FCF) give per-share value directly; EV multiples (EV/EBITDA, EV/EBIT, EV/Sales) give an
enterprise value that the sheet bridges to equity using net debt and other deductions.

**Use when:** almost always for profitable companies. It is the market reality check that a DCF lacks.

**Inputs:**
- Forward metrics (next fiscal year / NTM consensus), because forward multiples are what peers are quoted on.
- A peer range: bear = low end, base = median, bull = high end. State the peer set in `multiples_src`.
- FCF yield: enter it as a multiple of 1 / yield (a 6% yield is 16.7x).

**Pitfalls:**
- Mixing LTM metrics with forward multiples.
- Peers with very different growth or margins. Adjust the range, or say why the company deserves a premium or a discount.
- For ADRs and ADSs, convert per-share metrics to the ADS ratio and to USD first.

## Precedent Transactions

**Method.** EV / metric multiples paid in past acquisitions of similar companies, applied to the
target's metric. The bear, base and bull cases use the 25th percentile, median and 75th percentile multiples of the included deals.

**Use when:**
- there are at least ~4 reasonably similar deals in the last ~5–7 years
- you want a takeover value, or a floor/ceiling view in an M&A-active sector

**Skip or down-weight when:**
- deals are few or old
- deals were struck in a very different rate or multiple environment
- the company is too large for a realistic acquirer

**Pitfalls:**
- **Mismatched metrics:** deal multiples are usually LTM at announcement, so use the target's LTM metric too.
- **Mixed deal types:** synergy-driven strategic deals and PE deals price differently, so note the type of each deal.
- **Control premium:** precedent values include one. Present them as "what a buyer might pay", and give them a lower weight in a trading-value blend (0.5 is common).

## External values (DCF, trading comps)

If the user already has a DCF or comps valuation, add it under `external_values` with bear, base and
bull per-share values and a source (the file name). Those values come onto the football field and into the
weighted blend unchanged. This skill does not rebuild them.

## Weighting

The weights on the Football Field sheet are inputs. Sensible defaults:
- 1 for each method that fits (trading multiples included)
- 0.5 for precedents (control value)
- 0 for any method that does not fit

Always explain the weights you chose. The weighted value is a summary, not a different method.
