"""Demo Widgets Inc.: a FICTIONAL company that shows every field of a stock config. Copy to cfg_<ticker>.py and replace all of it.

Rules: every input has a note with its source and date; judgement calls start with ASSUMPTION, estimates with ESTIMATE.
Money and share counts are in millions.
"""
from cfg_common import DATE, Y5, case, peer
from auto_inputs import auto  # keeps the price editable by the daily job

TICKER = "DEMO"

CFG = dict(
    name="Demo Widgets Inc. (fictional)", short="Demo", ticker=TICKER, folder="models/demo", date=DATE,
    fye="Dec 31", base_label="FY2026E", base_fye="2026,12,31", years=Y5, g_step=0.005,
    rev_mode="growth", opex_mode="pct", capex_mode="pct",  # "abs" = $M instead of growth / % of sales
    opex_labels=["SG&A", "R&D", "Other opex", "Stock-based comp"],
    # Write the ticker out in full here: the daily job searches the file for auto("<TICKER>", "price", ...)
    price=auto("DEMO", "price", 50.0, __file__), price_note="EXAMPLE: closing price, source and date.",
    shares=100.0, shares_note="EXAMPLE: shares outstanding from the cover of the latest 10-Q.",
    dilution=[("RSUs / options (treasury stock method)", 2.0, "ASSUMPTION: 2% dilution.")],
    # (label, $M, note, is_debt). Debt: positive with True. Minority interests and other claims: NEGATIVE with False.
    bridge=[("Cash and short-term investments (9/30/26)", 600.0, "EXAMPLE: balance sheet.", False),
            ("Minority interests (9/30/26)", -20.0, "EXAMPLE: balance sheet.", False),
            ("Long-term debt (9/30/26)", 900.0, "EXAMPLE: balance sheet.", True)],
    prior_label="FY2025A", prior_rev=1900.0, prior_note="EXAMPLE: annual report.",
    base=dict(rev=2000.0, rev_note="EXAMPLE: midpoint of company guidance.", gm=0.45, gm_note="EXAMPLE: last 12 months.",
              opm=0.20, opm_note="EXAMPLE: last 12 months."),
    wacc=dict(beta=1.1, beta_note="ASSUMPTION: peer average.",
              kd_spread=0.015, kd_note="ASSUMPTION: 1.5 points above the 10-year Treasury yield."),
    term_norm=dict(mode="capex", norm_nwc=True),
    # 13 values per case, each with a reason: revenue growth, gross margin, 4 cost lines, D&A, capex, working capital
    # (% of sales change), tax rate, WACC premium, terminal growth, exit EV/EBITDA
    cases={
        "BEAR": case([[.00, .01, .02, .02, .02], [.43] * 5, [.13] * 5, [.07] * 5, [.01] * 5, [.02] * 5,
                      [.04] * 5, [.04] * 5, [.10] * 5, .23, 0.0, .02, 8.0],
                     ["Bear: demand stalls."] + ["Bear: reason and evidence here."] * 12),
        "BASE": case([[.05, .05, .05, .04, .04], [.45] * 5, [.12] * 5, [.07] * 5, [.01] * 5, [.02] * 5,
                      [.04] * 5, [.04] * 5, [.10] * 5, .23, 0.0, .03, 10.0],
                     ["Base: in line with guidance."] + ["Base: reason and evidence here."] * 12),
        "BULL": case([[.09, .09, .08, .07, .06], [.47] * 5, [.12] * 5, [.07] * 5, [.01] * 5, [.02] * 5,
                      [.04] * 5, [.04] * 5, [.10] * 5, .23, 0.0, .035, 12.0],
                     ["Bull: new product succeeds."] + ["Bull: reason and evidence here."] * 12),
    },
    peers=[peer("Example Peer One", "EXA", 5000, .44, 1200, 11000, 12000, 700),
           peer("Example Peer Two", "EXB", 3000, .41, 600, 5400, 6000, 330),
           peer("Example Peer Three", "EXC", 1500, .48, 400, 4300, 4200, 240)],
    target_ltm=dict(rev=1980, gm=.45, ebitda=480, mcap=5000, ev=5300, ni=290, src="EXAMPLE: last 12 months."),
    comps_title="WIDGET MAKERS: COMPARABLE COMPANY ANALYSIS", comps_notes=["Fictional peers."],
)
