#!/usr/bin/env python3
"""Build a multi-method equity valuation workbook (DDM, Residual Income, SOTP, Precedent
Transactions + football field) from a JSON config.

Every derived number is a live Excel formula; only inputs are hard-coded (blue font, grey fill,
with a source comment). Bear / Base / Bull are shown side by side so the football field can use
all three at once.

Usage:  python3 build_valuation.py config.json [output.xlsx]
The config format is documented in references/config_schema.md and shown in assets/example_*.json.
"""
import json
import sys
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as CL

# ----------------------------------------------------------------------------- styles
BLUE, BLACK, GREEN, WHITE = "0000FF", "000000", "008000", "FFFFFF"
F_HDR, F_SUB, F_IN, F_OUT = "1F4E79", "D9E1F2", "F2F2F2", "BDD7EE"
PCT, MULT, X2 = "0.0%", '0.0"x"', "0.00"
CASES = ["Bear", "Base", "Bull"]
CASE_KEYS = ["bear", "base", "bull"]
WARN = []


def fill(c):
    return PatternFill("solid", fgColor=c)


def cur_fmts(sym):
    return (f'{sym}#,##0;({sym}#,##0);"-"', f'{sym}#,##0.00;({sym}#,##0.00);"-"')


def put(ws, ref, val, fmt=None, color=BLACK, bold=False, bg=None, note=None, align="right"):
    c = ws[ref]
    c.value = val
    c.font = Font(color=color, bold=bold)
    if fmt:
        c.number_format = fmt
    if bg:
        c.fill = fill(bg)
    if note:
        c.comment = Comment(note, "valuation")
        c.comment.width, c.comment.height = 320, 110
    c.alignment = Alignment(horizontal=align, vertical="center")
    return c


def inp(ws, ref, val, src, fmt=None):
    if not src:
        WARN.append(f"{ws.title}!{ref}: no source given")
        src = "Source: NOT PROVIDED - add a source"
    elif not src.lower().startswith(("source", "assumption")):
        src = "Source: " + src
    return put(ws, ref, val, fmt, color=BLUE, bg=F_IN, note=src)


def link(ws, ref, formula, fmt=None, bold=False):
    return put(ws, ref, formula, fmt, color=GREEN, bold=bold)


def label(ws, ref, text, bold=False, indent=0):
    c = ws[ref]
    c.value = text
    c.font = Font(bold=bold)
    c.alignment = Alignment(horizontal="left", indent=indent)


def section(ws, row, text, c1, c2):
    ws.cell(row=row, column=c1, value=text)
    for col in range(c1, c2 + 1):
        cell = ws.cell(row=row, column=col)
        cell.fill = fill(F_HDR)
        cell.font = Font(bold=True, color=WHITE)
    ws.merge_cells(start_row=row, start_column=c1, end_row=row, end_column=c2)


def subhdr(ws, row, labels, start_col=1):
    for i, t in enumerate(labels):
        c = ws.cell(row=row, column=start_col + i, value=t)
        c.fill, c.font = fill(F_SUB), Font(bold=True)
        c.alignment = Alignment(horizontal="center")


def box(ws, r1, r2, c1, c2, weight="medium"):
    s = Side(style=weight)
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            cell = ws.cell(row=r, column=c)
            b = cell.border
            cell.border = Border(left=s if c == c1 else b.left, right=s if c == c2 else b.right,
                                 top=s if r == r1 else b.top, bottom=s if r == r2 else b.bottom)


def widths(ws, first=44, rest=13, n=14):
    ws.column_dimensions["A"].width = first
    for i in range(2, n + 2):
        ws.column_dimensions[CL(i)].width = rest


def title(ws, cfg, text):
    put(ws, "A1", f"{cfg['company']} ({cfg['ticker']}) — {text}", bold=True, align="left").font = Font(bold=True, size=14)
    put(ws, "A2", f"Valuation date {cfg['date']} | {cfg.get('currency', 'USD')} {cfg.get('units', 'millions')} except per-share | "
                  "Blue = input, black = formula, green = link to another sheet", align="left")


def sens_axis(base, step):
    return [base + (i - 2) * step for i in range(5)]


def live_axes(ws, s0, ke_cell, g_cell, ke_step, g_step):
    """Write 5x5 sensitivity headers as formulas centred on the model's own base-case cells, so the
    centre always equals the base case even after inputs change. Steps are editable inputs."""
    label(ws, f"H{s0 + 1}", "Ke step"); inp(ws, f"I{s0 + 1}", ke_step, "Assumption: sensitivity step for cost of equity (rows)", PCT)
    label(ws, f"H{s0 + 2}", "g step"); inp(ws, f"I{s0 + 2}", g_step, "Assumption: sensitivity step for terminal growth (columns)", PCT)
    put(ws, f"A{s0 + 1}", "Ke  \\  g", bold=True, bg=F_SUB, align="center")
    for j in range(5):
        put(ws, f"{CL(2 + j)}{s0 + 1}", f"={g_cell}+({j - 2})*$I${s0 + 2}", PCT, bold=True, bg=F_SUB, align="center")
    for i in range(5):
        put(ws, f"A{s0 + 2 + i}", f"={ke_cell}+({i - 2})*$I${s0 + 1}", PCT, bold=True, bg=F_SUB, align="center")


# ----------------------------------------------------------------------------- inputs sheet
def build_inputs(wb, cfg, A):
    ws = wb.active
    ws.title = "Inputs"
    title(ws, cfg, "Multi-Method Valuation: Inputs")
    m = cfg["market"]
    section(ws, 4, "MARKET DATA", 1, 4)
    label(ws, "A5", "Current share price"); inp(ws, "B5", m["price"], m.get("price_src"), A["PS"])
    label(ws, "A6", "Diluted shares outstanding (M)"); inp(ws, "B6", m["shares"], m.get("shares_src"), "#,##0.0")
    label(ws, "A7", "Market capitalisation"); put(ws, "B7", "=B5*B6", A["M"])
    label(ws, "A8", "Net debt (negative = net cash)"); inp(ws, "B8", m.get("net_debt", 0), m.get("net_debt_src"), A["M"])
    label(ws, "A9", "Other EV-to-equity deductions (minorities, prefs)"); inp(ws, "B9", m.get("other_deductions", 0),
                                                                              m.get("other_deductions_src", "Assumption: none"), A["M"])
    box(ws, 4, 9, 1, 4)

    k = cfg.get("cost_of_equity")
    if k:
        section(ws, 11, "COST OF EQUITY (CAPM)", 1, 4)
        label(ws, "A12", "Risk-free rate"); inp(ws, "B12", k["rf"], k.get("rf_src"), PCT)
        label(ws, "A13", "Levered beta"); inp(ws, "B13", k["beta"], k.get("beta_src"), X2)
        label(ws, "A14", "Equity risk premium"); inp(ws, "B14", k["erp"], k.get("erp_src"), PCT)
        label(ws, "A15", "Cost of equity (CAPM)", bold=True); put(ws, "B15", "=B12+B13*B14", PCT, bold=True)
        subhdr(ws, 16, ["By case"] + CASES)
        label(ws, "A17", "Premium / (discount) to CAPM")
        adj = k.get("case_adjustment", {"bear": 0.01, "base": 0.0, "bull": -0.005})
        for col, ck in zip("BCD", CASE_KEYS):
            inp(ws, f"{col}17", adj[ck], k.get("case_adjustment_src", "Assumption: case risk adjustment"), PCT)
        label(ws, "A18", "Cost of equity used", bold=True)
        for col in "BCD":
            put(ws, f"{col}18", f"=$B$15+{col}17", PCT, bold=True, bg=F_OUT)
        box(ws, 11, 18, 1, 4)

    ext = cfg.get("external_values", {})
    if ext:
        section(ws, 20, "VALUES FROM OTHER MODELS (per share)", 1, 4)
        subhdr(ws, 21, ["Method"] + CASES)
        r = 22
        A["ext_rows"] = {}
        for name, v in ext.items():
            label(ws, f"A{r}", name)
            for col, ck in zip("BCD", CASE_KEYS):
                inp(ws, f"{col}{r}", v[ck], v.get("src"), A["PS"])
            A["ext_rows"][name] = r
            r += 1
        box(ws, 20, r - 1, 1, 4)
    widths(ws, 50, 14, 4)


# ----------------------------------------------------------------------------- DDM
def build_ddm(wb, cfg, A):
    d = cfg["ddm"]
    N = len(d["growth"]["base"])
    ws = wb.create_sheet("DDM")
    tp = d.get("buyback_ps", 0) not in (0, None)
    A["ddm_label"] = "Dividend discount model (total payout)" if tp else "Dividend discount model"
    title(ws, cfg, "Dividend Discount Model (multi-stage" + (", total payout: dividends + buybacks)" if tp else ")"))
    YC = [CL(2 + i) for i in range(N)]
    LAST = YC[-1]
    section(ws, 4, "ASSUMPTIONS", 1, N + 1)
    subhdr(ws, 5, ["Assumption"] + CASES)
    label(ws, "A6", "Regular dividend per share, last full year"); inp(ws, "B6", d["d0"], d.get("d0_src"), A["PS"])
    label(ws, "A7", "Buybacks per share, last full year (0 = dividends-only DDM)")
    inp(ws, "B7", d.get("buyback_ps", 0), d.get("buyback_ps_src", "Assumption: dividends-only DDM (no buybacks)"), A["PS"])
    label(ws, "A8", "D0 used = distributions per share", bold=True); put(ws, "B8", "=B6+B7", A["PS"], bold=True)
    label(ws, "A9", "Cost of equity")
    for col in "BCD":
        link(ws, f"{col}9", f"=Inputs!{col}18", PCT)
    label(ws, "A10", "Terminal distribution growth (perpetuity)")
    for col, ck in zip("BCD", CASE_KEYS):
        inp(ws, f"{col}10", d["terminal_growth"][ck], d.get("terminal_growth_src"), PCT)
    box(ws, 4, 10, 1, N + 1)

    section(ws, 12, "DISTRIBUTION GROWTH BY YEAR", 1, N + 1)
    subhdr(ws, 13, ["Case"] + [f"Y{i + 1}" for i in range(N)])
    g_row = {}
    for i, (nm, ck) in enumerate(zip(CASES, CASE_KEYS)):
        r = 14 + i
        label(ws, f"A{r}", f"{nm} growth")
        for col, x in zip(YC, d["growth"][ck]):
            inp(ws, f"{col}{r}", x, d.get("growth_src", {}).get(ck) if isinstance(d.get("growth_src"), dict) else d.get("growth_src"), PCT)
        g_row[ck] = r
    box(ws, 12, 16, 1, N + 1)

    out = {}
    r0 = 18
    for nm, ck, kc in zip(CASES, CASE_KEYS, "BCD"):
        KE, G = f"${kc}$9", f"${kc}$10"
        section(ws, r0, f"{nm.upper()} CASE", 1, N + 1)
        subhdr(ws, r0 + 1, [""] + [f"Y{i + 1}" for i in range(N)])
        t, dv, df, pv = r0 + 2, r0 + 3, r0 + 4, r0 + 5
        label(ws, f"A{t}", "Period (years, end-of-year discounting)")
        label(ws, f"A{dv}", "Distribution per share" if tp else "Dividend per share")
        label(ws, f"A{df}", "Discount factor")
        label(ws, f"A{pv}", "PV of dividend")
        for i, col in enumerate(YC):
            put(ws, f"{col}{t}", 1 if i == 0 else f"={YC[i - 1]}{t}+1", "0",
                note="Structural: first projection year (end-of-year discounting)" if i == 0 else None)
            prev = "$B$8" if i == 0 else f"{YC[i - 1]}{dv}"
            put(ws, f"{col}{dv}", f"={prev}*(1+{col}{g_row[ck]})", A["PS"])
            put(ws, f"{col}{df}", f"=1/(1+{KE})^{col}{t}", "0.000")
            put(ws, f"{col}{pv}", f"={col}{dv}*{col}{df}", A["PS"])
        rows = dict(tv=r0 + 6, pvtv=r0 + 7, spv=r0 + 8, val=r0 + 9, tvp=r0 + 10)
        label(ws, f"A{rows['tv']}", f"Terminal value at end of Y{N}  = D{N}×(1+g)/(Ke−g)")
        put(ws, f"B{rows['tv']}", f"={LAST}{dv}*(1+{G})/({KE}-{G})", A["PS"])
        label(ws, f"A{rows['pvtv']}", "PV of terminal value"); put(ws, f"B{rows['pvtv']}", f"=B{rows['tv']}*{LAST}{df}", A["PS"])
        label(ws, f"A{rows['spv']}", "Sum of PV of dividends"); put(ws, f"B{rows['spv']}", f"=SUM(B{pv}:{LAST}{pv})", A["PS"])
        label(ws, f"A{rows['val']}", f"DDM VALUE PER SHARE — {nm.upper()}", bold=True)
        put(ws, f"B{rows['val']}", f"=B{rows['spv']}+B{rows['pvtv']}", A["PS"], bold=True, bg=F_OUT)
        label(ws, f"A{rows['tvp']}", "  Terminal value as % of value"); put(ws, f"B{rows['tvp']}", f"=B{rows['pvtv']}/B{rows['val']}", PCT)
        box(ws, r0, rows["tvp"], 1, N + 1)
        out[ck] = dict(val=f"B{rows['val']}", dv=(t, dv), df=df)
        r0 = rows["tvp"] + 2

    # summary
    section(ws, r0, "DDM SUMMARY", 1, N + 1)
    subhdr(ws, r0 + 1, [""] + CASES)
    label(ws, f"A{r0 + 2}", "Value per share", bold=True)
    label(ws, f"A{r0 + 3}", "Upside / (downside) vs current price")
    label(ws, f"A{r0 + 4}", "Implied forward yield at value (D1 / value)")
    A["ddm"] = {}
    for col, ck in zip("BCD", CASE_KEYS):
        put(ws, f"{col}{r0 + 2}", f"={out[ck]['val']}", A["PS"], bold=True, bg=F_OUT)
        put(ws, f"{col}{r0 + 3}", f"={col}{r0 + 2}/Inputs!$B$5-1", PCT)
        t, dv = out[ck]["dv"]
        put(ws, f"{col}{r0 + 4}", f"=B{dv}/{col}{r0 + 2}", PCT)
        A["ddm"][ck] = f"DDM!{col}{r0 + 2}"
    box(ws, r0, r0 + 4, 1, N + 1)

    # sensitivity: base case, Ke vs terminal g (full recalculation via SUMPRODUCT)
    s0 = r0 + 6
    t, dv = out["base"]["dv"]
    ke_ax = sens_axis(_base_ke(cfg), 0.005)
    g_ax = sens_axis(d["terminal_growth"]["base"], 0.005)
    _check_axes("DDM", ke_ax, g_ax)
    section(ws, s0, "SENSITIVITY — BASE CASE VALUE PER SHARE: COST OF EQUITY (rows) vs TERMINAL GROWTH (columns)", 1, 7)
    live_axes(ws, s0, "$C$9", "$C$10", 0.005, 0.005)
    DVR, TR = f"$B${dv}:${LAST}${dv}", f"$B${t}:${LAST}${t}"
    for i in range(5):
        r = s0 + 2 + i
        for j in range(5):
            c = CL(2 + j)
            f = (f"=SUMPRODUCT({DVR}/(1+$A{r})^{TR})+${LAST}${dv}*(1+{c}${s0 + 1})/($A{r}-{c}${s0 + 1})/(1+$A{r})^{N}")
            put(ws, f"{c}{r}", f, A["PS"], bold=(i == 2 and j == 2), bg=F_OUT if (i == 2 and j == 2) else None)
    box(ws, s0, s0 + 6, 1, 6)
    A["center"].append(("DDM", f"DDM!D{s0 + 4}", A["ddm"]["base"]))
    widths(ws, 52, 12, N + 1)
    ws.freeze_panes = "B4"


# ----------------------------------------------------------------------------- RIM
def build_rim(wb, cfg, A):
    d = cfg["rim"]
    N = len(d["roe"]["base"])
    ws = wb.create_sheet("RIM")
    title(ws, cfg, "Residual Income Model (book value + PV of excess returns)")
    YC = [CL(2 + i) for i in range(N)]
    LAST = YC[-1]
    section(ws, 4, "ASSUMPTIONS", 1, N + 1)
    subhdr(ws, 5, ["Assumption"] + CASES)
    label(ws, "A6", "Book value per share today (BV0)"); inp(ws, "B6", d["bv0"], d.get("bv0_src"), A["PS"])
    label(ws, "A7", "Cost of equity")
    for col in "BCD":
        link(ws, f"{col}7", f"=Inputs!{col}18", PCT)
    label(ws, "A8", "Terminal growth of residual income (0 or negative = fading excess returns)")
    for col, ck in zip("BCD", CASE_KEYS):
        inp(ws, f"{col}8", d["terminal_growth"][ck], d.get("terminal_growth_src"), PCT)
    box(ws, 4, 8, 1, N + 1)

    section(ws, 10, "RETURN ON EQUITY AND PAYOUT BY YEAR (ROE on opening book value)", 1, N + 1)
    subhdr(ws, 11, ["Driver"] + [f"Y{i + 1}" for i in range(N)])
    roe_row, pay_row = {}, {}
    r = 12
    for nm, ck in zip(CASES, CASE_KEYS):
        label(ws, f"A{r}", f"{nm} ROE")
        for col, x in zip(YC, d["roe"][ck]):
            inp(ws, f"{col}{r}", x, d.get("roe_src"), PCT)
        roe_row[ck] = r
        r += 1
    for nm, ck in zip(CASES, CASE_KEYS):
        label(ws, f"A{r}", f"{nm} payout ratio (dividends + buybacks / EPS)")
        for col, x in zip(YC, d["payout"][ck]):
            inp(ws, f"{col}{r}", x, d.get("payout_src"), PCT)
        pay_row[ck] = r
        r += 1
    box(ws, 10, r - 1, 1, N + 1)

    out = {}
    r0 = r + 1
    for nm, ck, kc in zip(CASES, CASE_KEYS, "BCD"):
        KE, G = f"${kc}$7", f"${kc}$8"
        section(ws, r0, f"{nm.upper()} CASE", 1, N + 1)
        subhdr(ws, r0 + 1, [""] + [f"Y{i + 1}" for i in range(N)])
        t, bo, eps, dps, bc, ri, df, pv = (r0 + 2 + i for i in range(8))
        for rr, txt in zip((t, bo, eps, dps, bc, ri, df, pv),
                           ("Period (years)", "Opening book value per share", "EPS = ROE × opening BV", "Distributions per share",
                            "Closing book value per share", "Residual income = EPS − Ke × opening BV", "Discount factor", "PV of residual income")):
            label(ws, f"A{rr}", txt)
        for i, col in enumerate(YC):
            put(ws, f"{col}{t}", 1 if i == 0 else f"={YC[i - 1]}{t}+1", "0",
                note="Structural: first projection year (end-of-year discounting)" if i == 0 else None)
            put(ws, f"{col}{bo}", "=$B$6" if i == 0 else f"={YC[i - 1]}{bc}", A["PS"])
            put(ws, f"{col}{eps}", f"={col}{bo}*{col}{roe_row[ck]}", A["PS"])
            put(ws, f"{col}{dps}", f"={col}{eps}*{col}{pay_row[ck]}", A["PS"])
            put(ws, f"{col}{bc}", f"={col}{bo}+{col}{eps}-{col}{dps}", A["PS"])
            put(ws, f"{col}{ri}", f"={col}{eps}-{KE}*{col}{bo}", A["PS"])
            put(ws, f"{col}{df}", f"=1/(1+{KE})^{col}{t}", "0.000")
            put(ws, f"{col}{pv}", f"={col}{ri}*{col}{df}", A["PS"])
        q = pv + 1
        label(ws, f"A{q}", f"Terminal value of residual income at end of Y{N} = RI{N}×(1+g)/(Ke−g)")
        put(ws, f"B{q}", f"={LAST}{ri}*(1+{G})/({KE}-{G})", A["PS"])
        label(ws, f"A{q + 1}", "PV of terminal value"); put(ws, f"B{q + 1}", f"=B{q}*{LAST}{df}", A["PS"])
        label(ws, f"A{q + 2}", "Sum of PV of residual income"); put(ws, f"B{q + 2}", f"=SUM(B{pv}:{LAST}{pv})", A["PS"])
        label(ws, f"A{q + 3}", f"RIM VALUE PER SHARE — {nm.upper()}  (BV0 + PV RI + PV TV)", bold=True)
        put(ws, f"B{q + 3}", f"=$B$6+B{q + 2}+B{q + 1}", A["PS"], bold=True, bg=F_OUT)
        label(ws, f"A{q + 4}", "  Implied price / book"); put(ws, f"B{q + 4}", f"=B{q + 3}/$B$6", MULT)
        box(ws, r0, q + 4, 1, N + 1)
        out[ck] = dict(val=f"B{q + 3}", t=t, bo=bo, eps=eps)
        r0 = q + 6

    section(ws, r0, "RIM SUMMARY", 1, N + 1)
    subhdr(ws, r0 + 1, [""] + CASES)
    label(ws, f"A{r0 + 2}", "Value per share", bold=True)
    label(ws, f"A{r0 + 3}", "Upside / (downside) vs current price")
    label(ws, f"A{r0 + 4}", "Implied price / book")
    A["rim"] = {}
    for col, ck in zip("BCD", CASE_KEYS):
        put(ws, f"{col}{r0 + 2}", f"={out[ck]['val']}", A["PS"], bold=True, bg=F_OUT)
        put(ws, f"{col}{r0 + 3}", f"={col}{r0 + 2}/Inputs!$B$5-1", PCT)
        put(ws, f"{col}{r0 + 4}", f"={col}{r0 + 2}/$B$6", MULT)
        A["rim"][ck] = f"RIM!{col}{r0 + 2}"
    box(ws, r0, r0 + 4, 1, N + 1)

    s0 = r0 + 6
    o = out["base"]
    ke_ax = sens_axis(_base_ke(cfg), 0.005)
    g_ax = sens_axis(d["terminal_growth"]["base"], 0.01)
    _check_axes("RIM", ke_ax, g_ax)
    section(ws, s0, "SENSITIVITY — BASE CASE VALUE PER SHARE: COST OF EQUITY (rows) vs RI TERMINAL GROWTH (columns)", 1, 7)
    live_axes(ws, s0, "$C$7", "$C$8", 0.005, 0.01)
    EPS, BO, TR = f"$B${o['eps']}:${LAST}${o['eps']}", f"$B${o['bo']}:${LAST}${o['bo']}", f"$B${o['t']}:${LAST}${o['t']}"
    for i in range(5):
        r = s0 + 2 + i
        for j in range(5):
            c = CL(2 + j)
            f = (f"=$B$6+SUMPRODUCT(({EPS}-$A{r}*{BO})/(1+$A{r})^{TR})"
                 f"+(${LAST}${o['eps']}-$A{r}*${LAST}${o['bo']})*(1+{c}${s0 + 1})/($A{r}-{c}${s0 + 1})/(1+$A{r})^{N}")
            put(ws, f"{c}{r}", f, A["PS"], bold=(i == 2 and j == 2), bg=F_OUT if (i == 2 and j == 2) else None)
    box(ws, s0, s0 + 6, 1, 6)
    A["center"].append(("RIM", f"RIM!D{s0 + 4}", A["rim"]["base"]))
    widths(ws, 60, 12, N + 1)
    ws.freeze_panes = "B4"


# ----------------------------------------------------------------------------- SOTP
def build_sotp(wb, cfg, A):
    d = cfg["sotp"]
    ws = wb.create_sheet("SOTP")
    title(ws, cfg, "Sum-of-the-Parts Valuation")
    section(ws, 4, "SEGMENT VALUES (enterprise value)", 1, 10)
    subhdr(ws, 5, ["Segment", "Metric", "Metric value", "Bear x", "Base x", "Bull x", "EV Bear", "EV Base", "EV Bull", "Method"])
    r = 6
    for s in d["segments"]:
        label(ws, f"A{r}", s["name"])
        if "values" in s:  # segment valued elsewhere (e.g. its own DCF): enter EV per case directly
            put(ws, f"B{r}", s.get("metric_label", "direct EV"), align="center")
            for col, ck in zip("GHI", CASE_KEYS):
                inp(ws, f"{col}{r}", s["values"][ck], s.get("values_src"), A["M"])
        else:
            put(ws, f"B{r}", s["metric_label"], align="center")
            inp(ws, f"C{r}", s["metric"], s.get("metric_src"), A["M"])
            for col, ck in zip("DEF", CASE_KEYS):
                inp(ws, f"{col}{r}", s["multiples"][ck], s.get("multiples_src"), MULT)
            for col, mc in zip("GHI", "DEF"):
                put(ws, f"{col}{r}", f"=$C{r}*{mc}{r}", A["M"])
        put(ws, f"J{r}", s.get("method", "multiple" if "values" not in s else "own DCF"), align="left")
        r += 1
    last = r - 1
    box(ws, 5, last, 1, 10, "thin")
    rows = {}
    for key, txt in [("tev", "Total enterprise value of segments"), ("nd", "(−) Net debt"), ("oth", "(−) Other deductions (minorities, prefs)"),
                     ("eq0", "Equity value before conglomerate discount"), ("disc", "Conglomerate / holding-company discount"),
                     ("eq", "Equity value after discount"), ("sh", "Diluted shares (M)"), ("ps", "SOTP VALUE PER SHARE"),
                     ("up", "Upside / (downside) vs current price")]:
        rows[key] = r
        label(ws, f"A{r}", txt, bold=key in ("tev", "eq", "ps"))
        r += 1
    for col, ck in zip("GHI", CASE_KEYS):
        put(ws, f"{col}{rows['tev']}", f"=SUM({col}6:{col}{last})", A["M"], bold=True)
        link(ws, f"{col}{rows['nd']}", "=-Inputs!$B$8", A["M"])
        link(ws, f"{col}{rows['oth']}", "=-Inputs!$B$9", A["M"])
        put(ws, f"{col}{rows['eq0']}", f"=SUM({col}{rows['tev']}:{col}{rows['oth']})", A["M"])
        inp(ws, f"{col}{rows['disc']}", d.get("discount", {}).get(ck, 0), d.get("discount_src", "Assumption: no discount"), PCT)
        put(ws, f"{col}{rows['eq']}", f"={col}{rows['eq0']}*(1-{col}{rows['disc']})", A["M"], bold=True)
        link(ws, f"{col}{rows['sh']}", "=Inputs!$B$6", "#,##0.0")
        put(ws, f"{col}{rows['ps']}", f"={col}{rows['eq']}/{col}{rows['sh']}", A["PS"], bold=True, bg=F_OUT)
        put(ws, f"{col}{rows['up']}", f"={col}{rows['ps']}/Inputs!$B$5-1", PCT)
    box(ws, 4, r - 1, 1, 10)
    A["sotp"] = {ck: f"SOTP!{col}{rows['ps']}" for col, ck in zip("GHI", CASE_KEYS)}
    widths(ws, 46, 13, 10)
    ws.column_dimensions["J"].width = 30


# ----------------------------------------------------------------------------- precedents
def build_precedents(wb, cfg, A):
    d = cfg["precedents"]
    ws = wb.create_sheet("Precedents")
    title(ws, cfg, "Precedent Transactions (control value)")
    ml = d.get("metric_label", "LTM EBITDA")
    section(ws, 4, "TRANSACTIONS", 1, 9)
    subhdr(ws, 5, ["Target", "Acquirer", "Date", "Deal EV", ml, f"EV / {ml}", "Include (1/0)", "Used multiple", "Notes"])
    r = 6
    for t in d["deals"]:
        src = t.get("src")
        label(ws, f"A{r}", t["target"])
        put(ws, f"B{r}", t.get("acquirer", ""), align="left")
        put(ws, f"C{r}", t.get("date", ""), align="center")
        inp(ws, f"D{r}", t["ev"], src, A["M"])
        inp(ws, f"E{r}", t["metric"], src, A["M"])
        put(ws, f"F{r}", f"=D{r}/E{r}", MULT)
        inp(ws, f"G{r}", t.get("include", 1), "Assumption: 1 = include in statistics, 0 = exclude (outlier / not comparable)", "0")
        put(ws, f"H{r}", f'=IF(G{r}=1,F{r},"")', MULT)
        put(ws, f"I{r}", t.get("note", ""), align="left")
        r += 1
    last = r - 1
    box(ws, 5, last, 1, 9, "thin")
    H = f"$H$6:$H${last}"
    r += 1
    section(ws, r, "MULTIPLE STATISTICS (included deals only)", 1, 4)
    stats = [("Count", f"=COUNT({H})", "0"), ("Minimum", f"=MIN({H})", MULT), ("25th percentile", f"=QUARTILE({H},1)", MULT),
             ("Median", f"=MEDIAN({H})", MULT), ("75th percentile", f"=QUARTILE({H},3)", MULT), ("Maximum", f"=MAX({H})", MULT)]
    srow = {}
    for i, (nm, f, fmt) in enumerate(stats):
        label(ws, f"A{r + 1 + i}", nm)
        put(ws, f"B{r + 1 + i}", f, fmt)
        srow[nm] = r + 1 + i
    box(ws, r, r + len(stats), 1, 4)
    r += len(stats) + 2

    section(ws, r, "IMPLIED VALUE OF TARGET", 1, 4)
    subhdr(ws, r + 1, [""] + CASES)
    label(ws, f"A{r + 2}", f"Target {ml}"); inp(ws, f"B{r + 2}", d["target_metric"], d.get("target_metric_src"), A["M"])
    put(ws, f"C{r + 2}", f"=$B{r + 2}", A["M"]); put(ws, f"D{r + 2}", f"=$B{r + 2}", A["M"])
    label(ws, f"A{r + 3}", "Multiple applied (Bear = 25th pct, Base = median, Bull = 75th pct)")
    for col, st in zip("BCD", ("25th percentile", "Median", "75th percentile")):
        put(ws, f"{col}{r + 3}", f"=$B${srow[st]}", MULT)
    keys = ["ev", "nd", "oth", "eq", "ps", "up", "prem"]
    txt = ["Implied enterprise value", "(−) Net debt", "(−) Other deductions", "Implied equity value",
           "PRECEDENTS VALUE PER SHARE (includes control premium)", "Upside / (downside) vs current price",
           "Note: precedent values include a control premium; compare with takeover-premium history, not with trading value"]
    rr = {k: r + 4 + i for i, k in enumerate(keys)}
    for k, t in zip(keys, txt):
        label(ws, f"A{rr[k]}", t, bold=k in ("ev", "eq", "ps"))
    for col in "BCD":
        put(ws, f"{col}{rr['ev']}", f"={col}{r + 2}*{col}{r + 3}", A["M"], bold=True)
        link(ws, f"{col}{rr['nd']}", "=-Inputs!$B$8", A["M"])
        link(ws, f"{col}{rr['oth']}", "=-Inputs!$B$9", A["M"])
        put(ws, f"{col}{rr['eq']}", f"=SUM({col}{rr['ev']}:{col}{rr['oth']})", A["M"], bold=True)
        put(ws, f"{col}{rr['ps']}", f"={col}{rr['eq']}/Inputs!$B$6", A["PS"], bold=True, bg=F_OUT)
        put(ws, f"{col}{rr['up']}", f"={col}{rr['ps']}/Inputs!$B$5-1", PCT)
    box(ws, r, rr["prem"], 1, 4)
    A["prec"] = {ck: f"Precedents!{col}{rr['ps']}" for col, ck in zip("BCD", CASE_KEYS)}
    widths(ws, 40, 14, 9)
    ws.column_dimensions["B"].width = 26
    ws.column_dimensions["I"].width = 36


# ----------------------------------------------------------------------------- trading multiples
def build_multiples(wb, cfg, A):
    d = cfg["multiples"]
    ws = wb.create_sheet("Multiples")
    title(ws, cfg, "Trading Multiples (what the market pays for peers today)")
    section(ws, 4, "VALUE PER SHARE FROM PEER MULTIPLES", 1, 11)
    subhdr(ws, 5, ["Multiple", "Basis", "Metric", "Metric value", "Bear x", "Base x", "Bull x",
                   "Value Bear", "Value Base", "Value Bull", "Peer note"])
    r = 6
    for m in d["rows"]:
        ev = m.get("basis", "equity") == "ev"
        label(ws, f"A{r}", m["name"])
        put(ws, f"B{r}", "EV-based" if ev else "per share", align="center")
        put(ws, f"C{r}", m["metric_label"], align="center")
        inp(ws, f"D{r}", m["metric"], m.get("metric_src"), A["M"] if ev else A["PS"])
        for col, ck in zip("EFG", CASE_KEYS):
            inp(ws, f"{col}{r}", m["multiples"][ck], m.get("multiples_src"), MULT)
        for vc, mc in zip("HIJ", "EFG"):
            f = (f"=($D{r}*{mc}{r}-Inputs!$B$8-Inputs!$B$9)/Inputs!$B$6" if ev else f"=$D{r}*{mc}{r}")
            put(ws, f"{vc}{r}", f, A["PS"])
        put(ws, f"K{r}", m.get("note", ""), align="left")
        r += 1
    last = r - 1
    label(ws, f"A{r}", "TRADING MULTIPLES VALUE PER SHARE (average of rows)", bold=True)
    for col in "HIJ":
        put(ws, f"{col}{r}", f"=AVERAGE({col}6:{col}{last})", A["PS"], bold=True, bg=F_OUT)
    label(ws, f"A{r + 1}", "Upside / (downside) vs current price")
    for col in "HIJ":
        put(ws, f"{col}{r + 1}", f"={col}{r}/Inputs!$B$5-1", PCT)
    box(ws, 4, r + 1, 1, 11)
    A["mult"] = {ck: f"Multiples!{col}{r}" for col, ck in zip("HIJ", CASE_KEYS)}
    widths(ws, 50, 13, 11)
    ws.column_dimensions["C"].width = 22
    ws.column_dimensions["K"].width = 40


# ----------------------------------------------------------------------------- football field
def build_football(wb, cfg, A):
    ws = wb.create_sheet("Football Field", 1)
    title(ws, cfg, "Valuation Summary (football field)")
    section(ws, 4, "VALUE PER SHARE BY METHOD", 1, 8)
    subhdr(ws, 5, ["Method", "Bear", "Base", "Bull", "Weight", "Chart: low", "Chart: range", "Base vs price"])
    methods = []
    wcfg = cfg.get("weights", {})
    for key, nm in (("ddm", A.get("ddm_label", "Dividend discount model")), ("rim", "Residual income model"),
                    ("sotp", "Sum of the parts"), ("mult", "Trading multiples (average)"),
                    ("prec", "Precedent transactions (control value)")):
        if key in A:
            methods.append((nm, A[key], wcfg.get(key, 0.5 if key == "prec" else 1)))
    for nm, r in A.get("ext_rows", {}).items():
        methods.append((nm, {ck: f"Inputs!{col}{r}" for col, ck in zip("BCD", CASE_KEYS)}, wcfg.get(nm, 1)))
    r = 6
    for nm, refs, w in methods:
        label(ws, f"A{r}", nm)
        for col, ck in zip("BCD", CASE_KEYS):
            link(ws, f"{col}{r}", f"={refs[ck]}", A["PS"])
        inp(ws, f"E{r}", w, "Assumption: method weight in the blended value (set to 0 to exclude a method that does not fit this company)", "0.00")
        put(ws, f"F{r}", f"=MIN(B{r}:D{r})", A["PS"])
        put(ws, f"G{r}", f"=MAX(B{r}:D{r})-MIN(B{r}:D{r})", A["PS"])
        put(ws, f"H{r}", f"=C{r}/Inputs!$B$5-1", PCT)
        r += 1
    last = r - 1
    label(ws, f"A{r}", "Current share price")
    link(ws, f"C{r}", "=Inputs!$B$5", A["PS"])
    put(ws, f"F{r}", f"=C{r}*0.995", A["PS"]); put(ws, f"G{r}", f"=C{r}*0.01", A["PS"])
    price_row = r
    r += 1
    label(ws, f"A{r}", "WEIGHTED VALUE PER SHARE", bold=True)
    for col in "BCD":
        put(ws, f"{col}{r}", f"=SUMPRODUCT({col}6:{col}{last},$E$6:$E${last})/SUM($E$6:$E${last})", A["PS"], bold=True, bg=F_OUT)
    put(ws, f"H{r}", f"=C{r}/Inputs!$B$5-1", PCT, bold=True, bg=F_OUT)
    box(ws, 4, r, 1, 8)
    A["blend_row"] = r

    ch = BarChart()
    ch.type, ch.grouping, ch.overlap = "bar", "stacked", 100
    ch.title = "Bear-to-bull value range by method"
    ch.y_axis.title = f"{cfg.get('currency', 'USD')} per share"
    data = Reference(ws, min_col=6, max_col=7, min_row=5, max_row=price_row)
    cats = Reference(ws, min_col=1, min_row=6, max_row=price_row)
    ch.add_data(data, titles_from_data=True)
    ch.set_categories(cats)
    ch.series[0].graphicalProperties.noFill = True
    ch.series[0].graphicalProperties.line.noFill = True
    ch.series[1].graphicalProperties.solidFill = "1F4E79"
    ch.legend = None
    ch.height, ch.width = max(7.5, 1.6 * (len(methods) + 1)), 20
    ch.x_axis.tickLblSkip = 1
    ch.x_axis.delete = False
    ch.y_axis.delete = False
    ch.x_axis.scaling.orientation = "maxMin"
    ws.add_chart(ch, f"A{r + 3}")
    widths(ws, 42, 13, 8)


def _base_ke(cfg):
    k = cfg["cost_of_equity"]
    return k["rf"] + k["beta"] * k["erp"] + k.get("case_adjustment", {}).get("base", 0)


def _check_axes(name, ke_ax, g_ax):
    if min(ke_ax) <= max(g_ax) + 0.005:
        raise SystemExit(f"{name}: sensitivity axes would put Ke at or below g (Ke {min(ke_ax):.1%} vs g {max(g_ax):.1%}). "
                         "Lower terminal growth or check the cost of equity.")


def validate(cfg):
    for k in ("company", "ticker", "date", "market"):
        if k not in cfg:
            raise SystemExit(f"config missing '{k}'")
    if ("ddm" in cfg or "rim" in cfg) and "cost_of_equity" not in cfg:
        raise SystemExit("ddm/rim need 'cost_of_equity'")
    k = cfg.get("cost_of_equity")
    for meth in ("ddm", "rim"):
        if meth in cfg:
            d = cfg[meth]
            series = ("growth",) if meth == "ddm" else ("roe", "payout")
            n = len(d[series[0]]["base"])
            for s in series:
                for ck in CASE_KEYS:
                    if len(d[s][ck]) != n:
                        raise SystemExit(f"{meth}.{s}.{ck} has {len(d[s][ck])} years, expected {n}")
            for ck in CASE_KEYS:
                ke = k["rf"] + k["beta"] * k["erp"] + k.get("case_adjustment", {}).get(ck, {"bear": .01, "base": 0, "bull": -.005}[ck])
                if ke <= d["terminal_growth"][ck]:
                    raise SystemExit(f"{meth} {ck}: cost of equity {ke:.2%} <= terminal growth {d['terminal_growth'][ck]:.2%}")
    for m in cfg.get("multiples", {}).get("rows", []):
        if m.get("basis", "equity") not in ("equity", "ev"):
            raise SystemExit(f"multiples row {m.get('name')}: basis must be 'equity' or 'ev'")
    if not any(m in cfg for m in ("ddm", "rim", "sotp", "multiples", "precedents")) and not cfg.get("external_values"):
        raise SystemExit("config has no valuation method")


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    cfg = json.load(open(sys.argv[1]))
    validate(cfg)
    out = sys.argv[2] if len(sys.argv) > 2 else f"{cfg['ticker']}_MultiMethod_Valuation_{cfg['date']}.xlsx"
    sym = cfg.get("currency_symbol", "$")
    M, PS = cur_fmts(sym)
    A = {"M": M, "PS": PS, "center": []}
    wb = Workbook()
    build_inputs(wb, cfg, A)
    if "ddm" in cfg:
        build_ddm(wb, cfg, A)
    if "rim" in cfg:
        build_rim(wb, cfg, A)
    if "sotp" in cfg:
        build_sotp(wb, cfg, A)
    if "multiples" in cfg:
        build_multiples(wb, cfg, A)
    if "precedents" in cfg:
        build_precedents(wb, cfg, A)
    build_football(wb, cfg, A)
    for ws in wb.worksheets:  # print each sheet landscape, one page wide
        ws.page_setup.orientation = "landscape"
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    wb.save(out)
    meta = {"output": out, "football_field_blend_row": A["blend_row"], "sensitivity_centers": A["center"], "warnings": WARN}
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
