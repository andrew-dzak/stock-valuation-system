"""Quality grade of a company from its reported annual results only (fundamentals.json), never from our forecasts.

Severe (one is enough for Caution): operating loss in the latest year; interest cover under 3x; net debt with no EBITDA.
Warnings (3 or more = Caution, 1-2 = Watch, none = Strong):
  net debt over 3.5x EBITDA; free cash flow after stock pay negative in 2 of the last 3 years; sales lower than at the
  start of the period; operating margin down by more than a quarter against the average of the earlier years;
  return on invested capital under 8% (median of 3 years); share count up more than 3% a year.
A test without data is listed in `not_checked`; if a core test could not run, the grade cannot be Strong.
"""
from statistics import mean, median

CORE = {"margin trend", "leverage", "return on capital"}


def _r(x, n=3):
    return None if x is None else round(x, n)


def grade(years):
    if not years or len(years) < 3:
        return {"grade": "Unrated", "flags": ["Fewer than 3 years of reported results"], "basis": "reported"}
    severe, warn, skipped = [], [], []
    last, first, n = years[-1], years[0], len(years) - 1

    if last["op"] <= 0:
        severe.append("Operating loss")
    cover = last["op"] / last["interest"] if last.get("interest") and last["interest"] > 0 else None
    if cover is not None and 0 < cover < 3:
        severe.append(f"Low interest cover ({cover:.1f}x)")
    if last.get("debt") and cover is None:
        skipped.append("interest cover")

    lev = None
    if last.get("debt") is None or last.get("cash") is None or last.get("ebitda") is None:
        skipped.append("leverage")
    else:
        net = last["debt"] - last["cash"]
        if last["ebitda"] > 0:
            lev = net / last["ebitda"]
            if lev > 3.5:
                warn.append(f"High debt ({lev:.1f}x EBITDA)")
        elif net > 0:
            severe.append("Net debt, no EBITDA")

    fcf = [y["fcf"] - (y.get("sbc") or 0) for y in years[-3:]]
    if any(y.get("sbc") is None for y in years[-3:]):
        skipped.append("stock pay in cash flow")
    burns = sum(x < 0 for x in fcf)
    if burns >= 2:
        warn.append(f"Burned cash in {burns} of 3 years")

    cagr = None
    if first["rev"] > 0 and last["rev"] > 0:
        cagr = (last["rev"] / first["rev"]) ** (1 / n) - 1
        if cagr < 0:
            warn.append(f"Sales shrinking ({cagr * 100:.1f}%/yr)")
    elif last["rev"] <= 0:
        warn.append("No sales")

    margins = [y["op"] / y["rev"] for y in years if y["rev"] > 0]
    if len(margins) < 3:
        skipped.append("margin trend")
    elif mean(margins[:-1]) > 0 and margins[-1] < 0.75 * mean(margins[:-1]):
        warn.append(f"Margin fell ({mean(margins[:-1]) * 100:.1f}% to {margins[-1] * 100:.1f}%)")

    roics = [y["op"] * (1 - (0.25 if y.get("tax") is None else y["tax"])) / y["ic"]
             for y in years[-3:] if y.get("ic") and y["ic"] > 0]
    roic = median(roics) if len(roics) >= 2 else None
    if roic is None:
        skipped.append("return on capital")
    elif roic < 0.08:
        warn.append(f"Low return on capital ({roic * 100:.1f}%)")

    counts = [(i, y["shares"]) for i, y in enumerate(years) if y.get("shares")]
    dil = None
    if len(counts) >= 2:
        (i0, s0), (i1, s1) = counts[0], counts[-1]
        dil = (s1 / s0) ** (1 / (i1 - i0)) - 1
        if dil > 0.03:
            warn.append(f"Share count up {dil * 100:.0f}%/yr")
    else:
        skipped.append("share count")

    flags = severe + warn
    if severe or len(flags) >= 3:
        g = "Caution"
    elif flags or CORE & set(skipped):
        g = "Watch"
    else:
        g = "Strong"
    if g == "Watch" and not flags:
        flags = ["Not checked: " + ", ".join(sorted(CORE & set(skipped)))]
    return {"grade": g, "flags": flags, "basis": "reported", "from": first["end"], "through": last["end"],
            "sales_cagr": _r(cagr), "op_margin": _r(margins[-1]) if margins else None, "roic": _r(roic),
            "net_debt_ebitda": _r(lev, 2), "interest_cover": _r(cover, 1), "share_growth": _r(dil),
            "not_checked": skipped}
