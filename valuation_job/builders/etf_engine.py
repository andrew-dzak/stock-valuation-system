"""Shared formula-driven ETF look-through DCF + Comps workbook builder (openpyxl).

Imports RF_USD and ERP from cfg_common.py. Uniform discount rates across Bear/Base/Bull and explicit country/regional risk premium.
Payout is not an input: it is 1 - next-year growth / ROE, so faster growth has to be paid for with retained
earnings. Base exit P/E is today's trailing P/E; any re-rating belongs in the Bull case.
"""
import datetime as _dt
import json
import os
import subprocess
import sys
import tempfile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter as CL

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from cfg_common import ERP, ERP_NOTE, RF_USD, RF_USD_NOTE  # noqa: E402
from dcf_engine import (  # noqa: E402
    BLUE, FONT, GREEN, GREY, LEFT, LIGHT, MULT, OUTF, PCT, PS, USD1,
    box, hdr, inp, label, put, section,
)

RECALC = os.path.join(_HERE, "recalc", "recalc.py")
ROOT = os.path.dirname(os.path.dirname(_HERE))


def _recalc(path):
    res = subprocess.run(["python3", RECALC, path, "90"], capture_output=True, text=True)
    out = res.stdout
    return json.loads(out[out.index("{"):])


def _holdings_sheet(ws, cfg):
    date = cfg["date"]
    put(ws, "A1", f"{cfg['ticker']} — TOP 10 HOLDINGS SNAPSHOT", bold=True, align=LEFT, size=14)
    put(ws, "A2", cfg.get("holdings_subtitle", "Representative top positions; exact weights shift daily with market movements and rebalancing."), align=LEFT)
    put(ws, "A3", f"As of {date} | Total fund holdings: {cfg['holdings_count']} | Source: {cfg['holdings_src']}", align=LEFT)
    section(ws, 5, "TOP HOLDINGS & WEIGHTS", "A", "D")
    hdr(ws, 6, ["Company", "Ticker", "Portfolio Weight", "Sector / Country Note"])
    r0 = 7
    for i, (nm, tk, w, note) in enumerate(cfg["top_holdings"]):
        r = r0 + i
        label(ws, f"A{r}", nm, bold=True)
        put(ws, f"B{r}", tk)
        inp(ws, f"C{r}", w, f"Source: {cfg['holdings_src']}", "0.00%")
        put(ws, f"D{r}", note, align=LEFT)
    rl = r0 + len(cfg["top_holdings"]) - 1
    t = rl + 2
    label(ws, f"A{t}", "Covered top-10 weight", bold=True)
    put(ws, f"C{t}", f"=SUM(C{r0}:C{rl})", "0.00%", bold=True, fill=OUTF)
    box(ws, 5, t, 1, 4)
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 17
    ws.column_dimensions["D"].width = 48
    ws.freeze_panes = "B7"


def build_etf_comps(cfg, path):
    date = cfg["date"]
    wb = Workbook()
    ws = wb.active
    ws.title = "ETF Comps"
    peers = cfg["peers"]
    put(ws, "A1", cfg["comps_title"], bold=True, align=LEFT, size=14)
    put(ws, "A2", " • ".join(f"{p[0]} ({p[1]})" for p in peers), align=LEFT)
    put(ws, "A3", f"As of {date} | Multiples & yields from public issuer/data pages (indicative only); prices Yahoo Finance", align=LEFT)
    section(ws, 5, "VALUATION, YIELD & RISK COMPARISON", "A", "K")
    hdr(ws, 6, [
        "Fund", "Ticker", "Exposure", "Expense Ratio", "Trailing P/E",
        "Forward P/E", "Fwd Earnings Yield", "Div Yield", "Beta", "1Y Px Return", "Holdings",
    ])
    for i, p in enumerate(peers):
        nm, tk, exp, er, tpe, fpe, dy, bt, r1, nh, src = p
        r = 7 + i
        s = f"Source: {src}, accessed {date}."
        label(ws, f"A{r}", nm, bold=(tk == cfg["ticker"]))
        put(ws, f"B{r}", tk, bold=(tk == cfg["ticker"]))
        put(ws, f"C{r}", exp, align=LEFT)
        inp(ws, f"D{r}", er, s, "0.00%")
        inp(ws, f"E{r}", tpe if tpe is not None else "n/a", s, MULT)
        inp(ws, f"F{r}", fpe if fpe is not None else "n/a", s, MULT)
        put(ws, f"G{r}", f'=IF(ISNUMBER(F{r}),1/F{r},"n/a")', PCT)
        inp(ws, f"H{r}", dy if dy is not None else "n/a", s, PCT)
        inp(ws, f"I{r}", bt if bt is not None else "n/a", s, "0.00")
        inp(ws, f"J{r}", r1 if r1 is not None else "n/a", s, PCT)
        inp(ws, f"K{r}", nh, s, "#,##0")
    rl = 6 + len(peers)
    r_med = rl + 2
    label(ws, f"A{r_med}", "Peer median (excl. SPY if last)", bold=True)
    for col in "ABCDEFGHIJK":
        ws[f"{col}{r_med}"].fill = GREY
    peer_end = rl - 1 if peers[-1][1] == "SPY" else rl
    for col, fmt in [("D", "0.00%"), ("E", MULT), ("F", MULT), ("G", PCT), ("H", PCT), ("I", "0.00"), ("J", PCT)]:
        put(ws, f"{col}{r_med}", f'=IFERROR(MEDIAN({col}8:{col}{peer_end}),"n/a")', fmt, fill=GREY)
    r_disc = r_med + 1
    label(ws, f"A{r_disc}", f"{cfg['ticker']} P/E discount vs peer median / vs SPY", bold=True)
    if peers[-1][1] == "SPY":
        put(ws, f"F{r_disc}", f'=TEXT(IFERROR(F7/F{r_med}-1,0),"0%")&" / "&TEXT(IFERROR(F7/F{rl}-1,0),"0%")', None, bold=True)
    else:
        put(ws, f"F{r_disc}", f'=IFERROR(F7/F{r_med}-1,"n/a")', PCT, bold=True)
    box(ws, 5, r_disc, 1, 11)

    n0 = r_disc + 2
    section(ws, n0, "NOTES & METHODOLOGY", "A", "K")
    for k, tx in enumerate(cfg["comps_notes"]):
        put(ws, f"A{n0+1+k}", tx, align=LEFT)
    box(ws, n0, n0 + len(cfg["comps_notes"]), 1, 11)

    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["C"].width = 26
    for col in "BDEFGHIJK":
        ws.column_dimensions[col].width = 14
    ws.freeze_panes = "C7"

    _holdings_sheet(wb.create_sheet("Top Holdings"), cfg)
    wb.save(path)


def build_etf_dcf(cfg, path):
    date = cfg["date"]
    wb = Workbook()
    d = wb.active
    d.title = "DCF"
    _holdings_sheet(wb.create_sheet("Top Holdings"), cfg)
    w = wb.create_sheet("Discount Rate")

    YRS = [f"Y{k}" for k in range(1, 11)]
    P = [CL(6 + k) for k in range(10)]  # F..O
    put(d, "A1", f"{cfg['name']} ({cfg['ticker']}) — Look-Through Earnings/FCF DCF", bold=True, align=LEFT, size=14)
    put(d, "A2", f"Valuation date {date} | per ETF unit, USD | 10-year two-stage earnings/FCF model | Clean ERP {ERP*100:.1f}%", align=LEFT)
    label(d, "A4", "Case Selector (1=Bear, 2=Base, 3=Bull)", bold=True)
    inp(d, "C4", 2, "Input: 1=Bear, 2=Base, 3=Bull.")
    label(d, "A5", "Selected Case", bold=True)
    put(d, "C5", '=CHOOSE(C4,"Bear","Base","Bull")', bold=True, fill=OUTF)

    section(d, 7, "MARKET DATA & FUND INPUTS", "A", "O")
    R_PX, R_TPE, R_FPE, R_FEY, R_EPS, R_DY, R_TER, R_AUM, R_NH, R_ROE = 8, 9, 10, 11, 12, 13, 14, 15, 16, 17
    rows = [
        (R_PX, f"ETF unit price (USD, close {cfg['px_date']})", "inp", cfg["price"], PS, cfg["price_note"]),
        (R_TPE, "Trailing P/E (fund portfolio)", "inp", cfg["trailing_pe"], MULT, cfg["pe_note"]),
        (R_FPE, "Forward (NTM) P/E (fund portfolio)", "inp", cfg["fwd_pe"], MULT, cfg["fwd_pe_note"]),
        (R_FEY, "Implied forward earnings yield", "f", f"=1/C{R_FPE}", PCT, None),
        (R_EPS, "NTM consensus earnings per unit ($)", "f", f"=C{R_PX}/C{R_FPE}", PS, None),
        (R_DY, "Dividend yield (trailing / indicated)", "inp", cfg["div_yield"], PCT, cfg["div_note"]),
        (R_TER, "Fund expense ratio (TER, deducted from discount rate)", "inp", cfg["expense_ratio"], "0.00%", cfg["er_note"]),
        (R_AUM, "Assets under management ($B)", "inp", cfg["aum_b"], USD1, cfg["aum_note"]),
        (R_NH, "Number of holdings", "inp", cfg["holdings_count"], "#,##0", cfg["holdings_src"]),
        (R_ROE, "Return on equity (sets how much growth costs)", "inp", cfg["roe"], PCT, cfg["roe_note"]),
    ]
    for r, lab, kind, v, fmt, note in rows:
        label(d, f"A{r}", lab, bold=(r in (R_FPE, R_EPS)))
        if kind == "inp":
            inp(d, f"C{r}", v, note, fmt)
        else:
            put(d, f"C{r}", v, fmt, bold=(r in (R_FPE, R_EPS)))
    box(d, 7, R_ROE, 1, 15)

    spec = [
        ("Cycle adjustment to NTM EPS (Y1)", "sc", PCT),
        ("EPS growth vs prior year", "yr", PCT),
        ("Payout (% of earnings) = 1 - next-year growth / ROE", "yr", PCT),
        ("Discount-rate premium / (discount)", "sc", PCT),
        ("Terminal growth rate", "sc", PCT),
        ("Exit P/E on Y10 earnings (x)", "sc", MULT),
    ]
    cases, why = cfg["cases"], cfg["why"]
    blk = {}
    r = R_ROE + 2
    for name in ("BEAR", "BASE", "BULL", "SEL"):
        blk[name] = r
        title = f"{name} CASE ASSUMPTIONS" if name != "SEL" else "SELECTED CASE (drives the model) — =CHOOSE(case, Bear, Base, Bull)"
        section(d, r, title, "A", "O")
        hdr(d, r + 1, ["Assumption"] + [None] * 4 + YRS)
        for k, (lab, kind, fmt) in enumerate(spec):
            rr = r + 2 + k
            label(d, f"A{rr}", lab, bold=(name == "SEL"))
            cols = P if kind == "yr" else ["F"]
            for ci, c in enumerate(cols):
                if kind == "yr" and k == 1 and ci == 0:
                    put(d, f"{c}{rr}", "NTM")
                    continue
                if name == "SEL":
                    put(d, f"{c}{rr}", f"=CHOOSE($C$4,{c}{blk['BEAR']+2+k},{c}{blk['BASE']+2+k},{c}{blk['BULL']+2+k})", fmt)
                elif k == 2:
                    nxt = f"{P[ci + 1]}{r + 3}" if ci < 9 else f"$F${r + 6}"
                    put(d, f"{c}{rr}", f"=MAX(0,1-{nxt}/$C${R_ROE})", fmt)
                else:
                    v = cases[name][k]
                    v = v[ci] if kind == "yr" else v
                    inp(d, f"{c}{rr}", v, "Assumption — " + why[name][k], fmt)
        box(d, r, r + 1 + len(spec), 1, 15)
        r += len(spec) + 3

    S = blk["SEL"] + 2
    sCYC, sG, sCONV, sPREM, sTG, sPE = S, S + 1, S + 2, S + 3, S + 4, S + 5

    I0 = r
    section(d, I0, "LOOK-THROUGH EARNINGS & FREE CASH FLOW PER UNIT (USD)", "A", "O")
    hdr(d, I0 + 1, ["(per unit)"] + [None] * 4 + YRS)
    EPS, GR, FCF, PER, DF, PV = I0 + 2, I0 + 3, I0 + 4, I0 + 5, I0 + 6, I0 + 7
    for rr, t in [
        (EPS, "Earnings per unit"), (GR, "  % growth"), (FCF, "Free cash flow per unit"),
        (PER, "Discount period (mid-year)"), (DF, "Discount factor"), (PV, "PV of FCF"),
    ]:
        label(d, f"A{rr}", t, bold=(rr in (EPS, FCF, PV)))
    T = I0 + 10
    tv = {"r": T, "g": T + 1, "pe": T + 2, "gord": T + 3, "exit": T + 4, "wt": T + 5, "tvb": T + 6, "pvtv": T + 7}
    R_, G_, PE_ = f"$C${tv['r']}", f"$C${tv['g']}", f"$C${tv['pe']}"
    for k, c in enumerate(P):
        put(d, f"{c}{EPS}", f"=$C${R_EPS}*(1+$F${sCYC})" if k == 0 else f"={P[k-1]}{EPS}*(1+{c}{sG})", "$0.000", bold=True)
        put(d, f"{c}{GR}", f"={c}{EPS}/$C${R_EPS}-1" if k == 0 else f"={c}{EPS}/{P[k-1]}{EPS}-1", PCT)
        put(d, f"{c}{FCF}", f"={c}{EPS}*{c}{sCONV}", "$0.000", bold=True, fill=OUTF)
        put(d, f"{c}{PER}", f"={k}+0.5", "0.0")
        put(d, f"{c}{DF}", f"=1/(1+{R_})^{c}{PER}", "0.000")
        put(d, f"{c}{PV}", f"={c}{FCF}*{c}{DF}", "$0.000", bold=True)

    items = [
        ("r", "Discount rate (cost of equity + case prem + TER)", f"='Discount Rate'!C8+F{sPREM}+C{R_TER}", PCT),
        ("g", "Terminal growth rate", f"=F{sTG}", PCT),
        ("pe", "Exit P/E on Y10 earnings", f"=F{sPE}", MULT),
        ("gord", "Terminal value — perpetuity growth ($)", f"=O{FCF}*(1+C{tv['g']})/(C{tv['r']}-C{tv['g']})", PS),
        ("exit", "Terminal value — exit P/E ($)", f"=O{EPS}*C{tv['pe']}", PS),
        ("tvb", "Blended terminal value ($)", f"=C{tv['wt']}*C{tv['exit']}+(1-C{tv['wt']})*C{tv['gord']}", PS),
        ("pvtv", "PV of terminal value ($)", f"=C{tv['tvb']}/(1+C{tv['r']})^10", PS),
    ]
    for key, lab, f, fmt in items:
        label(d, f"A{tv[key]}", lab, bold=(key in ("tvb", "pvtv")))
        put(d, f"C{tv[key]}", f, fmt, color=GREEN if "Discount Rate" in f else "000000", bold=(key in ("tvb", "pvtv")))
    label(d, f"A{tv['wt']}", "Weight on exit-P/E method")
    inp(d, f"C{tv['wt']}", 0.5, "ASSUMPTION: 50/50 blend of perpetuity-growth and exit-P/E terminal values.", PCT)
    box(d, I0, tv["pvtv"], 1, 15)

    V0 = tv["pvtv"] + 2
    section(d, V0, "VALUATION SUMMARY — INTRINSIC VALUE PER UNIT TODAY", "A", "O")
    v = {k: V0 + 1 + i for i, k in enumerate(["spv", "pvtv", "val", "tvpct", "px", "disc", "up", "_", "pg", "pe", "fpe", "fpe_c"])}
    vs = [
        ("spv", "Sum of PV of FCF, Y1-Y10", f"=SUM(F{PV}:O{PV})", PS),
        ("pvtv", "PV of terminal value", f"=C{tv['pvtv']}", PS),
        ("val", "IMPLIED VALUE PER UNIT — TODAY", f"=C{v['spv']}+C{v['pvtv']}", PS),
        ("tvpct", "  Terminal value as % of value", f"=C{v['pvtv']}/C{v['val']}", PCT),
        ("px", "Current unit price", f"=C{R_PX}", PS),
        ("disc", "Discount / (premium) to intrinsic value", f"=C{v['px']}/C{v['val']}-1", PCT),
        ("up", "Implied upside / (downside)", f"=C{v['val']}/C{v['px']}-1", PCT),
        ("pg", "  Value — perpetuity method only", f"=C{v['spv']}+C{tv['gord']}/(1+C{tv['r']})^10", PS),
        ("pe", "  Value — exit-P/E method only", f"=C{v['spv']}+C{tv['exit']}/(1+C{tv['r']})^10", PS),
        ("fpe", "  Implied forward P/E at intrinsic value", f"=C{v['val']}/C{R_EPS}", MULT),
        ("fpe_c", "  Market forward P/E today", f"=C{R_FPE}", MULT),
    ]
    for key, lab, f, fmt in vs:
        kb = key in ("val", "disc", "up")
        label(d, f"A{v[key]}", lab, bold=kb)
        put(d, f"C{v[key]}", f, fmt, bold=kb, fill=OUTF if kb else None)
    box(d, V0, v["fpe_c"], 1, 15)

    F0 = v["fpe_c"] + 2
    section(d, F0, "5-YEAR OUTLOOK — IMPLIED UNIT VALUE IN Y5 (dividends/FCF reinvested)", "A", "O")
    f = {k: F0 + 1 + i for i, k in enumerate(["v5", "acc", "p5", "cagr"])}
    fy = [
        ("v5", "Intrinsic value at Y5 (PV at Y5 of Y6-Y10 FCF + terminal value)",
         f"=SUMPRODUCT(K{FCF}:O{FCF}/(1+C{tv['r']})^(K{PER}:O{PER}-5))+C{tv['tvb']}/(1+C{tv['r']})^5", PS),
        ("acc", "Y1-Y5 FCF reinvested, compounded to Y5", f"=SUMPRODUCT(F{FCF}:J{FCF}*(1+C{tv['r']})^(5-F{PER}:J{PER}))", PS),
        ("p5", "IMPLIED UNIT VALUE — END OF Y5", f"=C{f['v5']}+C{f['acc']}", PS),
        ("cagr", "Implied annualized return from today's price", f"=(C{f['p5']}/C{R_PX})^(1/5)-1", PCT),
    ]
    for key, lab, fm, fmt in fy:
        kb = key in ("p5", "cagr")
        label(d, f"A{f[key]}", lab, bold=kb)
        put(d, f"C{f[key]}", fm, fmt, bold=kb, fill=OUTF if kb else None)
    box(d, F0, f["cagr"], 1, 15)

    def t1(rr, cg):
        # Y10 payout moves with the terminal growth being flexed
        o_fcf = f"$O${EPS}*MAX(0,1-{cg}/$C${R_ROE})"
        return (
            f"=SUMPRODUCT($F${FCF}:$N${FCF}/(1+{rr})^$F${PER}:$N${PER})+{o_fcf}/(1+{rr})^$O${PER}"
            f"+($C${tv['wt']}*$O${EPS}*{PE_}+(1-$C${tv['wt']})*{o_fcf}*(1+{cg})/({rr}-{cg}))/(1+{rr})^10"
        )

    def t2(dg, pe):
        eps = []
        for k, c in enumerate(P):
            if k == 0:
                eps.append(f"($F${EPS})")
            else:
                eps.append("($F$%d*%s)" % (EPS, "*".join(f"(1+${pc}${sG}+{dg})" for pc in P[1:k + 1])))
        # Y1-Y9 payout falls when growth is flexed up; Y10 payout depends on terminal growth only
        pay = [f"MAX(0,${c}${sCONV}-{dg}/$C${R_ROE})" if k < 9 else f"${c}${sCONV}" for k, c in enumerate(P)]
        parts = [f"{eps[k]}*{pay[k]}/(1+{R_})^${c}${PER}" for k, c in enumerate(P)]
        tvx = f"($C${tv['wt']}*{eps[-1]}*{pe}+(1-$C${tv['wt']})*{eps[-1]}*$O${sCONV}*(1+{G_})/({R_}-{G_}))"
        return f"={'+'.join(parts)}+{tvx}/(1+{R_})^10"

    def t3(rb, cr):
        rr = f"({cr}+{rb}*'Discount Rate'!$C$6+'Discount Rate'!$C$7+$F${sPREM}+$C${R_TER})"
        return t1(rr, G_)

    def sens(top, title, rl, clb, ra, ca, fn, rf, cf):
        section(d, top, title, "A", "G")
        put(d, f"A{top+1}", f"Rows: {rl}  |  Columns: {clb}  |  Output: implied value per unit today (USD)", align=LEFT)
        h = top + 2
        put(d, f"B{h}", "", fill=LIGHT)
        for j, x in enumerate(ca):
            put(d, f"{CL(3+j)}{h}", x, cf, bold=True, fill=LIGHT)
        for i, x in enumerate(ra):
            rr = h + 1 + i
            put(d, f"B{rr}", x, rf, bold=True, fill=LIGHT)
            for j in range(5):
                col = CL(3 + j)
                ctr = i == 2 and j == 2
                put(d, f"{col}{rr}", fn(f"$B{rr}", f"{col}${h}"), PS, bold=ctr, fill=OUTF if ctr else None)
        box(d, top, h + 5, 1, 7)
        return h + 5

    st = [-2, -1, 0, 1, 2]
    ax = lambda base, step: [f"={base}{'+' if s > 0 else ''}{s*step:g}" if s else f"={base}" for s in st]
    s1 = f["cagr"] + 2
    e1 = sens(s1, "SENSITIVITY 1 — DISCOUNT RATE vs TERMINAL GROWTH", "Discount rate", "Terminal growth", ax(R_, 0.01), ax(G_, 0.005), t1, PCT, PCT)
    e2 = sens(e1 + 2, "SENSITIVITY 2 — EPS GROWTH (Y2-Y10) vs EXIT P/E", "Δ EPS growth (pp/yr)", "Exit P/E",
              [s * 0.02 for s in st], ax(PE_, 2), t2, '+0%;-0%;0%', MULT)
    for rr in range(e2 - 4, e2 + 1):
        d[f"B{rr}"].font = Font(name=FONT, bold=True, color=BLUE)
    e3 = sens(e2 + 2, "SENSITIVITY 3 — BETA vs RISK-FREE RATE", "Beta", "Risk-free rate",
              ax("'Discount Rate'!$C$5", 0.2), ax("'Discount Rate'!$C$4", 0.005), t3, "0.00", PCT)
    d.column_dimensions["A"].width = 54
    d.column_dimensions["B"].width = 12
    for k in range(3, 16):
        d.column_dimensions[CL(k)].width = 13
    d.freeze_panes = "B4"

    # Discount Rate sheet
    put(w, "A1", f"{cfg['ticker']} — Discount Rate (Cost of Equity, CAPM + Country/FX Risk)", bold=True, align=LEFT, size=14)
    section(w, 3, "COST OF EQUITY", "A", "D")
    label(w, "A4", "Risk-free rate (10Y UST)")
    inp(w, "C4", RF_USD, RF_USD_NOTE, PCT)
    label(w, "A5", "Beta (assumption, equity risk)")
    inp(w, "C5", cfg["beta"], cfg["beta_note"], "0.00")
    label(w, "A6", "Equity risk premium")
    inp(w, "C6", ERP, ERP_NOTE, PCT)
    label(w, "A7", "Country / regional / FX risk premium")
    inp(w, "C7", cfg["crp"], cfg["crp_note"], PCT)
    label(w, "A8", "Cost of equity (before TER fee drag)", bold=True)
    put(w, "C8", "=C4+C5*C6+C7", PCT, bold=True, fill=OUTF)
    box(w, 3, 8, 1, 4)
    w.column_dimensions["A"].width = 40
    w.column_dimensions["C"].width = 15

    wb.save(path)
    return dict(val=v["val"], disc=v["disc"], up=v["up"], pg=v["pg"], pe=v["pe"], tvpct=v["tvpct"],
                r=tv["r"], p5=f["p5"], cagr=f["cagr"], s1=s1, e3=e3)


def build_and_verify(cfg, root=ROOT):
    date = cfg.get("date") or os.environ.get("VAL_DATE", _dt.date.today().isoformat())
    cfg = dict(cfg, date=date)
    out = os.path.join(root, cfg["folder"])
    os.makedirs(out, exist_ok=True)
    cp = os.path.join(out, f"{cfg['ticker']}_Comps_{date}.xlsx")
    dp = os.path.join(out, f"{cfg['ticker']}_DCF_Model_{date}.xlsx")
    build_etf_comps(cfg, cp)
    refs = build_etf_dcf(cfg, dp)
    for p in (cp, dp):
        res = _recalc(p)
        assert res["status"] == "success" and res.get("total_errors", 0) == 0, f"{p}: {res}"
    vals = {}
    centers = []
    extra = {}
    with tempfile.TemporaryDirectory(prefix=f"{cfg['ticker']}_cases_") as td:
        for case, nm in ((1, "bear"), (2, "base"), (3, "bull")):
            tmp = os.path.join(td, f"{cfg['ticker']}_case{case}.xlsx")
            wb = load_workbook(dp)
            wb["DCF"]["C4"] = case
            wb.save(tmp)
            res = _recalc(tmp)
            assert res["status"] == "success" and res.get("total_errors", 0) == 0, f"{tmp}: {res}"
            d = load_workbook(tmp, data_only=True)["DCF"]
            vals[nm] = round(float(d[f"C{refs['val']}"].value), 2)
            if case == 2:
                extra = {
                    "disc": round(float(d[f"C{refs['disc']}"].value), 4),
                    "up": round(float(d[f"C{refs['up']}"].value), 4),
                    "pg": round(float(d[f"C{refs['pg']}"].value), 2),
                    "pe": round(float(d[f"C{refs['pe']}"].value), 2),
                    "tvpct": round(float(d[f"C{refs['tvpct']}"].value), 4),
                    "r": round(float(d[f"C{refs['r']}"].value), 4),
                    "p5": round(float(d[f"C{refs['p5']}"].value), 2),
                    "cagr": round(float(d[f"C{refs['cagr']}"].value), 4),
                }
                for rr in range(refs["s1"], refs["e3"] + 1):
                    c = d[f"E{rr}"]
                    if c.fill.fgColor.rgb in ("00BDD7EE", "FFBDD7EE"):
                        centers.append(round(float(c.value), 2))
    assert len(centers) == 3 and all(abs(c - vals["base"]) <= 0.015 for c in centers), (cfg["ticker"], centers, vals["base"])
    assert 0 < vals["bear"] <= vals["base"] <= vals["bull"], (cfg["ticker"], vals)
    return dict(ticker=cfg["ticker"], comps=cp, dcf=dp, centers=centers, **vals, **extra)
