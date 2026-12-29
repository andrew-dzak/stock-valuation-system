"""Your ETFs for build_etfs.py. Copy the example, fill in sourced figures, then remove the example.

Each case: [first-year earnings surprise, EPS growth for years 2-10 (first item None), None, extra discount rate, terminal growth, exit P/E]
"""
import datetime as _dt
import os

DATE = os.environ.get("VAL_DATE", _dt.date.today().isoformat())

EXAMPLE = [
    dict(
        ticker="DEMOETF",
        name="Demo Small Cap Value ETF (fictional)",
        folder="models/demoetf",
        date=DATE,
        region="Example region",
        price=50.0,
        px_date="2026-01-02",
        price_note="EXAMPLE: write the source and date here.",
        trailing_pe=11.0,
        pe_note="EXAMPLE: write the source and date here.",
        fwd_pe=10.5,
        fwd_pe_note="EXAMPLE: write the source and date here.",
        div_yield=0.02,
        div_note="EXAMPLE: write the source and date here.",
        expense_ratio=0.0025,
        er_note="EXAMPLE: write the source and date here.",
        aum_b=1.0,
        aum_note="EXAMPLE: write the source and date here.",
        holdings_count=500,
        holdings_src="EXAMPLE: write the source and date here.",
        roe=0.12,
        roe_note="EXAMPLE: write the source and date here.",
        beta=1.1,
        beta_note="EXAMPLE: write the source and date here.",
        crp=0.0,
        crp_note="EXAMPLE: write the source and date here.",
        cases={
            "BEAR": [-0.15, [None, -0.05, 0.02, 0.04, 0.04, 0.04, 0.035, 0.035, 0.03, 0.03], None, 0.0, 0.025, 10.0],
            "BASE": [0.00, [None, 0.06, 0.06, 0.055, 0.055, 0.05, 0.05, 0.045, 0.045, 0.04], None, 0.0, 0.035, 11.0],
            "BULL": [0.05, [None, 0.10, 0.09, 0.08, 0.075, 0.07, 0.065, 0.06, 0.055, 0.05], None, 0.0, 0.040, 13.0],
        },
        why={
            "BEAR": [
                "Reason for this assumption.",
                "Reason for this assumption.",
                "Reason for this assumption.",
                "Reason for this assumption.",
                "Reason for this assumption.",
                "Reason for this assumption.",
            ],
            "BASE": [
                "Reason for this assumption.",
                "Reason for this assumption.",
                "Reason for this assumption.",
                "Reason for this assumption.",
                "Reason for this assumption.",
                "Reason for this assumption.",
            ],
            "BULL": [
                "Reason for this assumption.",
                "Reason for this assumption.",
                "Reason for this assumption.",
                "Reason for this assumption.",
                "Reason for this assumption.",
                "Reason for this assumption.",
            ],
        },
        top_holdings=[("Example Holding %s" % c, "EX" + c, 0.02, "Sector / country") for c in "ABCDEFGHIJ"],
        peers=[
            ("Example Value ETF", "EXV", "Small-Cap Value", 0.0025, 10.5, 10.0, 0.015, 1.0, 0.09, 800, "Example"),
            ("Example Index ETF", "EXI", "Small-Cap Index", 0.0010, 14.0, 13.0, 0.018, 1.0, 0.08, 600, "Example"),
        ],
        comps_title="EXAMPLE ETF COMPARISON",
        comps_notes=["Fictional figures."],
    ),
]

ETFS = []  # put your own ETFs here; ETFS = EXAMPLE builds the fictional one
