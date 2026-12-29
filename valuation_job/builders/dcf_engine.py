"""Generic formula-driven comps + DCF workbook builder (openpyxl)."""
import os, statistics
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter as CL
from cfg_common import RF_USD, RF_USD_NOTE, ERP, ERP_NOTE
from diagnostics import analyze_cfg

FONT = "Times New Roman"
DARK = PatternFill("solid", fgColor="1F4E79")
LIGHT = PatternFill("solid", fgColor="D9E1F2")
GREY = PatternFill("solid", fgColor="F2F2F2")
OUTF = PatternFill("solid", fgColor="BDD7EE")
BLUE, BLACK, GREEN, WHITE = "0000FF", "000000", "008000", "FFFFFF"
thick = Side(style="medium", color="1F4E79")
CENTER = Alignment(horizontal="center", vertical="center")
LEFT = Alignment(horizontal="left", vertical="center")
PCT, MULT = "0.0%", '0.0"x"'
USD = '#,##0;(#,##0);"-"'
USD1 = '#,##0.0;(#,##0.0);"-"'
PS = '$#,##0.00;($#,##0.00);"-"'
SH = '#,##0.0'


def put(ws, ref, val, fmt=None, color=BLACK, bold=False, fill=None, note=None, align=CENTER, size=11):
    c = ws[ref]
    c.value = val
    c.font = Font(name=FONT, size=size, color=color, bold=bold)
    c.alignment = align
    if fmt: c.number_format = fmt
    if fill: c.fill = fill
    if note:
        c.comment = Comment(note, "Claude")
        c.comment.width, c.comment.height = 340, 130
    return c


def inp(ws, ref, val, note, fmt=None):
    return put(ws, ref, val, fmt, color=BLUE, fill=GREY, note=note)


def label(ws, ref, text, bold=False):
    put(ws, ref, text, bold=bold, align=LEFT)


def section(ws, row, text, c1, c2):
    put(ws, f"{c1}{row}", text, color=WHITE, bold=True, fill=DARK, align=LEFT, size=12)
    for col in range(ws[f"{c1}{row}"].column + 1, ws[f"{c2}{row}"].column + 1):
        ws.cell(row=row, column=col).fill = DARK
    ws.merge_cells(f"{c1}{row}:{c2}{row}")


def hdr(ws, row, labels, start_col=1):
    for i, l in enumerate(labels):
        if l is not None:
            put(ws, f"{CL(start_col+i)}{row}", l, bold=True, fill=LIGHT)


def box(ws, r1, r2, c1, c2):
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            cell = ws.cell(row=r, column=c)
            b = cell.border
            cell.border = Border(left=thick if c == c1 else b.left, right=thick if c == c2 else b.right,
                                 top=thick if r == r1 else b.top, bottom=thick if r == r2 else b.bottom)


# ---------------------------------------------------------------- COMPS
def build_comps(cfg, path):
    peers, U = cfg["peers"], cfg.get("comps_units", "USD millions")
    wb = Workbook(); ws = wb.active; ws.title = "Comps"
    put(ws, "A1", cfg["comps_title"], bold=True, align=LEFT, size=14)
    put(ws, "A2", " • ".join(f"{p['name']} ({p['tk']})" for p in peers) + f"  |  Target: {cfg['name']} ({cfg['ticker']})", align=LEFT)
    put(ws, "A3", f"As of {cfg['date']} | All figures in {U} except ratios | LTM basis", align=LEFT)
    section(ws, 5, "OPERATING STATISTICS & FINANCIAL METRICS (LTM)", "A", "H")
    hdr(ws, 6, ["Company", "Ticker", "Revenue", "Rev Growth (YoY)", "Gross Profit", "Gross Margin", "EBITDA", "EBITDA Margin"])
    r0 = 7
    for i, p in enumerate(peers):
        r = r0 + i
        src = f"Source: {p['src']}, accessed {cfg['date']} (close {p['px_date']}). Rounded as displayed."
        label(ws, f"A{r}", p["name"], bold=True); put(ws, f"B{r}", p["tk"])
        inp(ws, f"C{r}", p["rev"], src + " LTM revenue.", USD1)
        inp(ws, f"D{r}", p.get("g", "n/a"), src + (" YoY growth." if p.get("g") not in (None, "n/a") else " LTM YoY growth not shown on source; excluded from stats."), PCT)
        inp(ws, f"E{r}", round(p["rev"] * p["gm"], 2), src + f" Gross margin {p['gm']:.2%} x LTM revenue (derived).", USD1)
        put(ws, f"F{r}", f"=IFERROR(E{r}/C{r},\"NM\")", PCT)
        inp(ws, f"G{r}", p["ebitda"], src + " LTM EBITDA (source definition; may include non-operating items).", USD1)
        put(ws, f"H{r}", f"=IFERROR(G{r}/C{r},\"NM\")", PCT)
    rl = r0 + len(peers) - 1
    stats = [("Maximum", "MAX({})"), ("75th Percentile", "QUARTILE({},3)"), ("Median", "MEDIAN({})"),
             ("25th Percentile", "QUARTILE({},1)"), ("Minimum", "MIN({})")]
    s0 = rl + 2
    for j, (nm, f) in enumerate(stats):
        r = s0 + j; label(ws, f"A{r}", nm, bold=True)
        for col in "ABCDEFGH": ws[f"{col}{r}"].fill = GREY
        for col in "DFH":
            put(ws, f"{col}{r}", f"=IFERROR({f.format(f'{col}{r0}:{col}{rl}')},\"n/a\")", PCT, fill=GREY)
    op_end = s0 + 4; box(ws, 5, op_end, 1, 8)
    t = cfg["target_ltm"]; rc = op_end + 2
    label(ws, f"A{rc}", f"{cfg['short']} (target)", bold=True); put(ws, f"B{rc}", cfg["ticker"])
    inp(ws, f"C{rc}", t["rev"], t["src"] + " LTM revenue.", USD1)
    inp(ws, f"D{rc}", t.get("g", "n/a"), t.get("g_note", "Not shown."), PCT)
    inp(ws, f"E{rc}", round(t["rev"] * t["gm"], 2) if t.get("gm") is not None else "n/a", t["src"] + " Derived from gross margin.", USD1)
    put(ws, f"F{rc}", f"=IFERROR(E{rc}/C{rc},\"NM\")", PCT)
    inp(ws, f"G{rc}", t["ebitda"], t["src"] + " LTM EBITDA.", USD1)
    put(ws, f"H{rc}", f"=IFERROR(G{rc}/C{rc},\"NM\")", PCT)
    box(ws, rc, rc, 1, 8)
    v0 = rc + 2
    section(ws, v0, "VALUATION MULTIPLES", "A", "H")
    hdr(ws, v0 + 1, ["Company", "Ticker", "Market Cap", "Enterprise Value", "Net Income (LTM)", "EV / Revenue", "EV / EBITDA", "P / E"])
    vr0 = v0 + 2
    for i, p in enumerate(peers):
        r, o = vr0 + i, r0 + i
        src = f"Source: {p['src']}, accessed {cfg['date']}."
        label(ws, f"A{r}", p["name"], bold=True); put(ws, f"B{r}", p["tk"])
        inp(ws, f"C{r}", p["mcap"], src + " Market cap.", USD1)
        inp(ws, f"D{r}", p["ev"], src + " Enterprise value.", USD1)
        inp(ws, f"E{r}", p["ni"], src + " LTM net income.", USD1)
        put(ws, f"F{r}", f'=IFERROR(D{r}/C{o},"NM")', MULT)
        put(ws, f"G{r}", f'=IF(G{o}>0,D{r}/G{o},"NM")', MULT)
        put(ws, f"H{r}", f'=IF(E{r}>0,C{r}/E{r},"NM")', MULT)
    vrl = vr0 + len(peers) - 1; vs0 = vrl + 2
    for j, (nm, f) in enumerate(stats):
        r = vs0 + j; label(ws, f"A{r}", nm, bold=True)
        for col in "ABCDEFGH": ws[f"{col}{r}"].fill = GREY
        for col in "FGH":
            put(ws, f"{col}{r}", f"=IFERROR({f.format(f'{col}{vr0}:{col}{vrl}')},\"NM\")", MULT, fill=GREY)
    val_end = vs0 + 4; box(ws, v0, val_end, 1, 8)
    rc2 = val_end + 2
    label(ws, f"A{rc2}", f"{cfg['short']} (target)", bold=True); put(ws, f"B{rc2}", cfg["ticker"])
    inp(ws, f"C{rc2}", t["mcap"], t["src"] + " Market cap.", USD1)
    inp(ws, f"D{rc2}", t["ev"], t["src"] + " Enterprise value (source method).", USD1)
    inp(ws, f"E{rc2}", t["ni"], t["src"] + " LTM net income.", USD1)
    put(ws, f"F{rc2}", f'=IFERROR(D{rc2}/C{rc},"NM")', MULT)
    put(ws, f"G{rc2}", f'=IF(G{rc}>0,D{rc2}/G{rc},"NM")', MULT)
    put(ws, f"H{rc2}", f'=IF(E{rc2}>0,C{rc2}/E{rc2},"NM")', MULT)
    box(ws, rc2, rc2, 1, 8)
    n0 = rc2 + 2
    section(ws, n0, "NOTES & METHODOLOGY", "A", "H")
    dates = ", ".join(sorted({str(p.get("px_date", cfg["date"])) for p in peers}))
    notes = ["Data: no institutional feed (S&P/FactSet/Daloopa) available; peer data from public sources/filings",
             f"  (rounded as displayed, close {dates}); company data from SEC EDGAR filings. Verify before relying on it."] + cfg["comps_notes"]
    for k, tx in enumerate(notes):
        put(ws, f"A{n0+1+k}", tx, align=LEFT)
    box(ws, n0, n0 + len(notes), 1, 8)
    ws.column_dimensions["A"].width = 24
    for col in "BCDEFGH": ws.column_dimensions[col].width = 17
    ws.freeze_panes = "C7"
    wb.save(path)
    evrev = [p["ev"] / p["rev"] for p in peers if p["rev"] > 0]
    eveb = [p["ev"] / p["ebitda"] for p in peers if p["ebitda"] > 0]
    return (statistics.median(evrev) if evrev else None, statistics.median(eveb) if eveb else None,
            len(eveb))


# ---------------------------------------------------------------- DCF
def build_capacity(wb, cfg, P, opm_ref):
    """Optional sheet: revenue, capex and D&A per case from one capacity schedule (GW added, $ per GW, GPU life).
    Year columns match the DCF sheet, so DCF scenario cells link to the same column. Returns {case: (rev, da%, capex%) rows}."""
    cap = cfg["capacity"]; ws = wb.create_sheet("Capacity"); L0, LC = P[0], P[-1]; PC = ["C", "D", "E"] + P
    put(ws, "A1", f"{cfg['name']} — Capacity schedule: revenue and capex linked through power capacity", bold=True, align=LEFT, size=14)
    put(ws, "A2", "Blue = input. A GW added costs capex in that year, earns half a year of revenue, then full revenue to the end of its contract, then the renewal price until the GPUs are replaced.", align=LEFT)
    hdr(ws, 4, ["Calendar year", "Unit"] + [None] * (len(PC)))
    for i, c in enumerate(PC): put(ws, f"{c}4", cap["first"] + i, "0", bold=True, fill=LIGHT)
    Y = lambda c: f"{c}$4"
    sh = {}
    r = 5
    for k, lab_, unit, v, n, f in cap["shared"]:
        label(ws, f"A{r}", lab_); put(ws, f"B{r}", unit); inp(ws, f"C{r}", v, n, f); sh[k] = f"$C${r}"; r += 1
    label(ws, f"A{r}", "Existing assets: installed GW by year"); put(ws, f"B{r}", "GW")
    for c, v in zip("CDE", cap["leg_gw"]): inp(ws, f"{c}{r}", v, cap["leg_gw_note"], "0.00")
    lg = r; r += 1
    label(ws, f"A{r}", "Existing assets: revenue per GW"); put(ws, f"B{r}", "$B/GW")
    for c, v in zip("CDE", cap["leg_price"]): inp(ws, f"{c}{r}", v, cap["leg_price_note"], "0.0")
    lp = r; r += 1
    label(ws, f"A{r}", "Existing assets: D&A run-off"); put(ws, f"B{r}", "$B")
    for c, v in zip(P, cap["leg_da"]): inp(ws, f"{c}{r}", v, cap["leg_da_note"], "0.0")
    ld = r; r += 2
    out = {}
    for nm in ("BEAR", "BASE", "BULL"):
        q = cap["cases"][nm]; section(ws, r, f"{nm} CASE", "A", LC); r += 1
        label(ws, f"A{r}", "GPU economic life (whole years)"); inp(ws, f"C{r}", int(q["life"]), q["why"]["life"], "0"); life = f"$C${r}"; r += 1
        label(ws, f"A{r}", "Renewal price vs original contract"); inp(ws, f"C{r}", q["ren"], q["why"]["ren"], PCT); ren = f"$C${r}"; r += 1
        rw = {}
        for k, lab_, unit, f in (("add", "New power added", "GW", "0.00"), ("price", "Revenue per GW, capacity installed this year", "$B/GW", "0.0"), ("capgw", "Capex per GW", "$B/GW", "0.0")):
            label(ws, f"A{r}", lab_); put(ws, f"B{r}", unit); rw[k] = r
            for c, v in zip(P, q[k]): inp(ws, f"{c}{r}", v, q["why"][k], f)
            if k == "price":
                for c in "CDE": put(ws, f"{c}{r}", f"={c}{lp}", f)
            r += 1
        for k, lab_, unit in (("repl", "GPUs replaced at end of life", "GW"), ("inst", "Total installed this year", "GW"), ("gw", "Active power, year end", "GW"), ("cx", "Capex", "$B"), ("rev", "Revenue", "$B"), ("da", "D&A", "$B"),
                              ("orev", "Revenue to DCF", "$M"), ("oda", "D&A to DCF", "% rev"), ("ocx", "Capex to DCF", "% rev"), ("rpg", "Check: revenue per average GW", "$B/GW"), ("cf", "Check: cash flow of 1 GW installed in the final year (pre-tax, by age)", "$B")):
            label(ws, f"A{r}", lab_, bold=k in ("orev", "oda", "ocx")); put(ws, f"B{r}", unit); rw[k] = r; r += 1
        for i, c in enumerate("CDE"):
            put(ws, f"{c}{rw['inst']}", f"={c}{lg}", "0.00"); put(ws, f"{c}{rw['gw']}", f"=SUM($C{rw['inst']}:{c}{rw['inst']})", "0.00")
        prev = "E"
        for c in P:
            g = lambda k, cc=c: f"{cc}{rw[k]}"
            put(ws, g("repl"), f"={prev}{rw['gw']}/{life}" if c == LC else f"=SUMIF($C$4:{prev}$4,{Y(c)}-{life},$C{rw['inst']}:{prev}{rw['inst']})", "0.00",
                note="Final year uses fleet / life, so the terminal value rests on normal replacement, not on one lumpy year." if c == LC else None)
            put(ws, g("inst"), f"={g('add')}+{g('repl')}", "0.00"); put(ws, g("gw"), f"={prev}{rw['gw']}+{g('add')}", "0.00")
            put(ws, g("cx"), f"={g('add')}*{g('capgw')}+{g('repl')}*{g('capgw')}*{sh['short']}", "0.0")
            age = f"({Y(c)}-$C$4:{Y(c)})"
            fac = f"(({age}=0)*0.5+({age}>=1)*({age}<{sh['term']})+({age}>={sh['term']})*({age}<{life})*{ren}+({age}={life})*0.5*{ren})"
            put(ws, g("rev"), f"=SUMPRODUCT($C{rw['inst']}:{g('inst')}*$C{rw['price']}:{g('price')}*{fac})", "0.0")
            a2 = f"({Y(c)}-${L0}$4:{Y(c)})"; dep = lambda n: f"(({a2}=0)*0.5+({a2}>=1)*({a2}<{n})+({a2}={n})*0.5)/{n}"
            put(ws, g("da"), f"={c}${ld}+SUMPRODUCT(${L0}{rw['cx']}:{g('cx')}*({sh['short']}*{dep(sh['dshort'])}+(1-{sh['short']})*{dep(sh['dlong'])}))", "0.0")
            put(ws, g("orev"), f"={g('rev')}*1000", USD, bold=True, fill=OUTF); put(ws, g("oda"), f"={g('da')}/{g('rev')}", PCT, bold=True, fill=OUTF); put(ws, g("ocx"), f"={g('cx')}/{g('rev')}", PCT, bold=True, fill=OUTF)
            put(ws, g("rpg"), f"={g('rev')}/AVERAGE({prev}{rw['gw']},{g('gw')})", "0.0"); prev = c
        for i, c in enumerate(PC):  # age 0..12
            put(ws, f"{c}{rw['cf']}", f"=-{LC}{rw['capgw']}" if i == 0 else f"=IF({i}<={life},{LC}{rw['price']}*({opm_ref(nm)})*IF({i}<={sh['term']},1,{ren}),0)", "0.0", color=BLACK if i == 0 else GREEN)
        label(ws, f"A{r}", "Check: pre-tax return on new capacity (compare with WACC)", bold=True); put(ws, f"C{r}", f"=IRR(C{rw['cf']}:{PC[-1]}{rw['cf']})", PCT, bold=True, fill=OUTF); r += 2
        out[nm] = (rw["orev"], rw["oda"], rw["ocx"])
    ws.column_dimensions["A"].width = 62
    for c in ["B"] + PC: ws.column_dimensions[c].width = 11
    ws.freeze_panes = "C5"
    return out


def build_dcf(cfg, path, med_evrev, med_eveb, n_eveb):
    N = len(cfg["years"])
    P = [CL(6 + k) for k in range(N)]           # projection columns F..
    LASTC = P[-1]; LASTN = 5 + N
    LASTX = max(LASTN, 10); LX = CL(LASTX)
    rev_abs, opex_abs, cap_abs = cfg["rev_mode"] == "abs", cfg["opex_mode"] == "abs", cfg["capex_mode"] == "abs"
    cur = cfg.get("currency_sym", "$")
    mu = cfg.get("money_unit", "$M")
    su = cfg.get("share_unit", "M")
    ps_fmt = cfg.get("ps_fmt", PS)
    sh_fmt = cfg.get("sh_fmt", SH)
    split_ps_fmt = cfg.get("split_ps_fmt", "$0.00")
    rf_label = cfg.get("rf_label", "Risk-free rate (10Y UST)")
    sub_units = cfg.get("subtitle_units", f"{cur} in millions except per-share")
    wb = Workbook(); d = wb.active; d.title = "DCF"; w = wb.create_sheet("WACC")
    put(d, "A1", f"{cfg['name']} ({cfg['ticker']}) — DCF Model", bold=True, align=LEFT, size=14)
    put(d, "A2", f"Ticker: {cfg['ticker']} | Valuation date: {cfg['date']} | FYE: {cfg['fye']} | {sub_units} | {N}-year projection", align=LEFT)
    label(d, "A4", "Case Selector (1=Bear, 2=Base, 3=Bull)", bold=True)
    inp(d, "C4", 2, "Input: 1=Bear, 2=Base, 3=Bull. All projections pull from the SELECTED CASE block.")
    label(d, "A5", "Selected Case", bold=True)
    put(d, "C5", '=CHOOSE(C4,"Bear","Base","Bull")', bold=True, fill=OUTF)

    # ---- market data & bridge
    section(d, 7, "MARKET DATA, SHARE COUNT & BALANCE SHEET", "A", LX)
    r = 8; R = {}
    label(d, f"A{r}", f"Current share price ({cur})"); inp(d, f"C{r}", cfg["price"], cfg["price_note"], ps_fmt); R["px"] = r; r += 1
    label(d, f"A{r}", f"Basic shares outstanding ({su})"); inp(d, f"C{r}", cfg["shares"], cfg["shares_note"], sh_fmt); R["sh"] = r; r += 1
    dil = []
    for lab_, v, n in cfg["dilution"]:
        label(d, f"A{r}", lab_); inp(d, f"C{r}", v, n, sh_fmt); dil.append(f"C{r}"); r += 1
    label(d, f"A{r}", f"Fully diluted shares ({su})", bold=True)
    put(d, f"C{r}", "=" + "+".join([f"C{R['sh']}"] + dil), sh_fmt, bold=True, fill=OUTF); R["fd"] = r; r += 1
    label(d, f"A{r}", f"Market cap — basic ({mu})"); put(d, f"C{r}", f"=C{R['px']}*C{R['sh']}", USD); R["mc"] = r; r += 1
    brows, debt_rows = [], []
    for lab_, v, n, is_debt in cfg["bridge"]:
        label(d, f"A{r}", lab_ + (" (debt, enter positive)" if is_debt else "")); inp(d, f"C{r}", v, n, USD)
        (debt_rows if is_debt else brows).append(f"C{r}"); r += 1
    label(d, f"A{r}", f"Net cash / (net debt) ({mu})", bold=True)
    put(d, f"C{r}", "=" + "+".join(brows) + "".join(f"-{x}" for x in debt_rows), USD, bold=True, fill=OUTF); R["nc"] = r; r += 1
    label(d, f"A{r}", f"Total debt ({mu})"); put(d, f"C{r}", "=" + "+".join(debt_rows) if debt_rows else 0, USD); R["debt"] = r; r += 1
    if cfg.get("winddown"):
        wrows = []
        for lab_, v, n in cfg["winddown"]:
            label(d, f"A{r}", f"  Wind-down: {lab_}"); inp(d, f"C{r}", v, n, USD); wrows.append(f"C{r}"); r += 1
        label(d, f"A{r}", f"Wind-down equity value ({mu}) — floor for equity value", bold=True)
        put(d, f"C{r}", f"=MAX(0,C{R['nc']}+" + "+".join(wrows) + ")", USD, bold=True, fill=OUTF,
            note="Value to shareholders if the company stopped now: net cash plus the wind-down adjustments above. Equity value never falls below this (management can abandon the plan).")
        R["wd"] = r; r += 1
    label(d, f"A{r}", "Valuation date"); inp(d, f"C{r}", f"=DATE({cfg['date'].replace('-', ',')})", "Input: valuation date (today).", "yyyy-mm-dd"); R["vd"] = r; r += 1
    label(d, f"A{r}", f"Stub: valuation date to end of base year {cfg['base_label']} (yrs)")
    put(d, f"C{r}", f"=(DATE({cfg['base_fye']})-C{R['vd']})/365", "0.00",
        note="Negative when the base fiscal year has already ended (projection year 1 has already started)."); R["stub"] = r
    bs_date = cfg.get("bs_date")
    if bs_date:
        r += 1; label(d, f"A{r}", "Balance sheet date")
        inp(d, f"C{r}", f"=DATE({bs_date})", cfg.get("bs_date_note", "Input: balance-sheet date."), "yyyy-mm-dd"); R["bs_dt"] = r
        r += 1; label(d, f"A{r}", "Year 1 remaining FCF weight (post balance-sheet date)")
        put(d, f"C{r}", f"=IF(C{R['bs_dt']}>DATE({cfg['base_fye']}),MAX(0,MIN(1,(DATE({cfg['base_fye']})+365-C{R['bs_dt']})/365)),1)", "0.000",
            note="Scales Year-1 FCF when the balance sheet is already partway into Year 1, avoiding double-counting cash already on the balance sheet."); R["y1_wt"] = r
    nol_cfg = cfg.get("nol_start")
    has_nol = nol_cfg is not None
    nol_cap = cfg.get("nol_cap", 0.80)
    if has_nol:
        nol_amt, nol_note = nol_cfg if isinstance(nol_cfg, (tuple, list)) else (nol_cfg, f"Input: opening NOL carryforward ({mu}).")
        r += 1; label(d, f"A{r}", f"Opening NOL carryforward ({mu})")
        inp(d, f"C{r}", nol_amt, nol_note, USD); R["nol0"] = r
    HC = None
    if cfg.get("case_haircut"):  # optional per-case equity-value haircut, e.g. {"BEAR": (0.15, "note")}; absent = no rows, formulas unchanged
        hrows = []
        for nm in ("BEAR", "BASE", "BULL"):
            r += 1; hv, hn = cfg["case_haircut"].get(nm, (0.0, "No haircut in this case."))
            label(d, f"A{r}", f"Equity-value haircut — {nm.title()} case (%)"); inp(d, f"C{r}", hv, "Assumption — " + hn, PCT); hrows.append(f"C{r}")
        r += 1; label(d, f"A{r}", "Equity-value haircut — selected case (%)", bold=True)
        put(d, f"C{r}", f"=CHOOSE($C$4,{','.join(hrows)})", PCT, bold=True, fill=OUTF,
            note="Applied to equity value (EV + net cash) before the floor, in the valuation summary, price outlook and sensitivity tables."); R["hc"] = r
        HC = f"$C${r}"
    hcut = (lambda x: f"({x})*(1-{HC})") if HC else (lambda x: x)
    clm_rows = []
    if cfg.get("claims"):  # optional [(label, shares M, strike $, note)] sorted by strike; absent = no rows, formulas unchanged
        ks = [c[2] for c in cfg["claims"]]; assert ks == sorted(ks), "claims must be sorted by strike"
        crow = []
        for lab_, n, k, note in cfg["claims"]:
            r += 1; label(d, f"A{r}", f"Contingent shares: {lab_} — shares ({su}) | strike ({cur})")
            inp(d, f"C{r}", n, note, sh_fmt); inp(d, f"D{r}", k, note, ps_fmt); crow.append(r)
        r += 1; c0 = r; label(d, f"A{r}", "  Per-share factors, none exercised (1/shares | 0)")
        put(d, f"C{r}", f"=1/C{R['fd']}", "0.00000000"); put(d, f"D{r}", 0, ps_fmt)
        for j in range(len(crow)):
            r += 1; label(d, f"A{r}", f"  Per-share factors, first {j+1} exercised (1/shares | proceeds per share)")
            rng = lambda col: f"{col}{crow[0]}:{col}{crow[j]}"
            put(d, f"C{r}", f"=1/(C{R['fd']}+SUM({rng('C')}))", "0.00000000")
            put(d, f"D{r}", f"=SUMPRODUCT({rng('C')},{rng('D')})/(C{R['fd']}+SUM({rng('C')}))", ps_fmt)
        clm_rows = list(range(c0, r + 1))
    # value per share: equity / shares; with claims, the lowest of the prefix results = the treasury-stock-method answer, scalar MIN (no CSE array quirk)
    per_share = (lambda x, s: "MIN(" + ",".join(f"({x})*$C${rr}+$D${rr}" for rr in clm_rows) + ")") if clm_rows else (lambda x, s: f"{x}/{s}")
    box(d, 7, r, 1, LASTX)
    PX, FD, NC, STUB = f"$C${R['px']}", f"$C${R['fd']}", f"$C${R['nc']}", f"$C${R['stub']}"
    FLOOR = f"$C${R['wd']}" if "wd" in R else "0"
    FLOOR_LAB = "floored at wind-down value" if "wd" in R else "floored at zero"

    # ---- scenario blocks
    lab_rev = f"Revenue ({mu})" if rev_abs else "Revenue growth (%)"
    ol = cfg.get("opex_labels", ["R&D", "S&M", "G&A", "Stock-based comp"])
    osfx = f" ({mu})" if opex_abs else " (% of revenue)"
    csfx = f" ({mu})" if cap_abs else " (% of revenue)"
    spec = [(lab_rev, "yr", USD if rev_abs else PCT), ("Gross margin (%)", "yr", PCT)] + \
           [(o + osfx, "yr", USD if opex_abs else PCT) for o in ol] + \
           [("D&A" + csfx, "yr", USD if cap_abs else PCT), ("CapEx" + csfx, "yr", USD if cap_abs else PCT),
            ("Δ NWC (% of Δ revenue)", "yr", PCT), ("Tax rate (%)", "sc", PCT),
            ("WACC premium / (discount) vs. CAPM", "sc", PCT), ("Terminal growth rate (%)", "sc", PCT),
            ("Exit EV / EBITDA multiple (x)", "sc", MULT)]
    NS = len(spec)  # 13
    blk = {}; links = []
    r += 2
    for name in ("BEAR", "BASE", "BULL", "SEL"):
        blk[name] = r
        title = f"{name} CASE ASSUMPTIONS" if name != "SEL" else "SELECTED CASE (drives the model) — =CHOOSE(case, Bear, Base, Bull)"
        section(d, r, title, "A", LX)
        hdr(d, r + 1, ["Assumption"] + [None] * 4 + cfg["years"])
        for k, (lab_, kind, fmt) in enumerate(spec):
            rr = r + 2 + k
            label(d, f"A{rr}", lab_, bold=(name == "SEL"))
            cols = P if kind == "yr" else ["F"]
            if name == "SEL":
                for c in cols:
                    put(d, f"{c}{rr}", f"=CHOOSE($C$4,{c}{blk['BEAR']+2+k},{c}{blk['BASE']+2+k},{c}{blk['BULL']+2+k})", fmt)
            else:
                v, note = cfg["cases"][name]["v"][k], "Assumption — " + cfg["cases"][name]["why"][k]
                if kind == "yr" and v == "capacity":  # linked to the Capacity sheet, filled in below
                    links.append((name, k, rr, fmt, note))
                elif kind == "yr":
                    for c, x in zip(P, v): inp(d, f"{c}{rr}", x, note, fmt)
                else:
                    inp(d, f"F{rr}", v, note, fmt)
        box(d, r, r + 1 + NS, 1, LASTX)
        r += NS + 3
    if links:  # k: 0 = revenue, 6 = D&A %, 7 = capex %
        opm = lambda nm: f"DCF!{LASTC}{blk[nm]+3}-" + "-".join(f"DCF!{LASTC}{blk[nm]+4+i}" for i in range(4))
        crows = build_capacity(wb, cfg, P, opm)
        for name, k, rr, fmt, note in links:
            for c in P: put(d, f"{c}{rr}", f"=Capacity!{c}{crows[name][{0: 0, 6: 1, 7: 2}[k]]}", fmt, color=GREEN, note=note)
    S = blk["SEL"] + 2
    sREV, sGM, sO, sDA, sCX, sNWC, sTAX, sPREM, sG, sEXIT = S, S + 1, [S + 2, S + 3, S + 4, S + 5], S + 6, S + 7, S + 8, S + 9, S + 10, S + 11, S + 12

    # ---- income statement & FCF
    I0 = r
    section(d, I0, f"INCOME STATEMENT & UNLEVERED FREE CASH FLOW ({mu})", "A", LX)
    hdr(d, I0 + 1, [f"({mu})", None, None, cfg.get("prior_label", ""), cfg["base_label"]] + cfg["years"])
    nol_rows = [
        f"Opening NOL ({mu})",
        f"NOL utilized (up to {int(round(nol_cap * 100))}% of EBIT)",
        f"Closing NOL ({mu})",
    ] if has_nol else []
    L = ["Revenue", "  % growth", "Gross profit (ex-D&A)", "  % gross margin"] + ol + ["Total operating expenses (ex-D&A)",
         "EBITDA", "  % EBITDA margin", "(-) D&A", "EBIT", "  % EBIT margin"] + nol_rows + ["(-) Taxes", "NOPAT", "(+) D&A add-back",
         "(-) CapEx", "(-) Δ Net working capital", "Unlevered free cash flow", "  % FCF margin"]
    row = {nm: I0 + 2 + i for i, nm in enumerate(L)}
    rv, gp, gm, tot = row["Revenue"], row["Gross profit (ex-D&A)"], row["  % gross margin"], row["Total operating expenses (ex-D&A)"]
    opx = [row[o] for o in ol]
    ebitda, ebm, da, ebit, em = row["EBITDA"], row["  % EBITDA margin"], row["(-) D&A"], row["EBIT"], row["  % EBIT margin"]
    nol_op = row[nol_rows[0]] if has_nol else None
    nol_u = row[nol_rows[1]] if has_nol else None
    nol_cl = row[nol_rows[2]] if has_nol else None
    tax, nopat, daa, cx, nwc = row["(-) Taxes"], row["NOPAT"], row["(+) D&A add-back"], row["(-) CapEx"], row["(-) Δ Net working capital"]
    fcf, fm = row["Unlevered free cash flow"], row["  % FCF margin"]
    gr = rv + 1
    for i, nm in enumerate(L):
        label(d, f"A{I0+2+i}", nm, bold=nm in ("Revenue", "EBIT", "EBITDA", "Unlevered free cash flow"))
    b = cfg["base"]
    if cfg.get("prior_rev") is not None:
        inp(d, f"D{rv}", cfg["prior_rev"], cfg["prior_note"], USD)
        put(d, f"E{gr}", f'=IFERROR(E{rv}/D{rv}-1,"NM")', PCT)
    inp(d, f"E{rv}", b["rev"], b["rev_note"], USD)
    if b.get("gm") is not None:
        inp(d, f"E{gm}", b["gm"], b["gm_note"], PCT); put(d, f"E{gp}", f"=E{rv}*E{gm}", USD)
    if b.get("opm") is not None:
        inp(d, f"E{em}", b["opm"], b["opm_note"], PCT); put(d, f"E{ebit}", f"=E{rv}*E{em}", USD,
                                                            note="Base-year EBIT shown for reference (per guidance/run-rate); not discounted.")
    prev = "E"
    for k, c in enumerate(P):
        put(d, f"{c}{rv}", f"={c}{sREV}" if rev_abs else f"={prev}{rv}*(1+{c}{sREV})", USD, bold=True)
        put(d, f"{c}{gr}", f'=IFERROR({c}{rv}/{prev}{rv}-1,"NM")', PCT)
        put(d, f"{c}{gp}", f"={c}{rv}*{c}{sGM}", USD)
        put(d, f"{c}{gm}", f'=IFERROR({c}{gp}/{c}{rv},"NM")', PCT)
        for orow, srow in zip(opx, sO):
            put(d, f"{c}{orow}", f"={c}{srow}" if opex_abs else f"={c}{rv}*{c}{srow}", USD)
        put(d, f"{c}{tot}", f"=SUM({c}{opx[0]}:{c}{opx[-1]})", USD)
        put(d, f"{c}{ebitda}", f"={c}{gp}-{c}{tot}", USD, bold=True)
        put(d, f"{c}{ebm}", f'=IFERROR({c}{ebitda}/{c}{rv},"NM")', PCT)
        put(d, f"{c}{da}", f"={c}{sDA}" if cap_abs else f"={c}{rv}*{c}{sDA}", USD)
        put(d, f"{c}{ebit}", f"={c}{ebitda}-{c}{da}", USD, bold=True)
        put(d, f"{c}{em}", f'=IFERROR({c}{ebit}/{c}{rv},"NM")', PCT)
        if has_nol:
            put(d, f"{c}{nol_op}", f"=$C${R['nol0']}" if k == 0 else f"={prev}{nol_cl}", USD)
            put(d, f"{c}{nol_u}", f"=MIN({nol_cap}*MAX(0,{c}{ebit}),{c}{nol_op})", USD)
            put(d, f"{c}{nol_cl}", f"={c}{nol_op}-{c}{nol_u}+MAX(0,-{c}{ebit})", USD)
            put(d, f"{c}{tax}", f"=MAX(0,({c}{ebit}-{c}{nol_u})*$F${sTAX})", USD)
        else:
            put(d, f"{c}{tax}", f"=MAX(0,{c}{ebit}*$F${sTAX})", USD)
        put(d, f"{c}{nopat}", f"={c}{ebit}-{c}{tax}", USD)
        put(d, f"{c}{daa}", f"={c}{da}", USD)
        put(d, f"{c}{cx}", f"={c}{sCX}" if cap_abs else f"={c}{rv}*{c}{sCX}", USD)
        put(d, f"{c}{nwc}", f"=({c}{rv}-{prev}{rv})*{c}{sNWC}", USD)
        put(d, f"{c}{fcf}", f"={c}{nopat}+{c}{daa}-{c}{cx}-{c}{nwc}", USD, bold=True, fill=OUTF)
        put(d, f"{c}{fm}", f'=IFERROR({c}{fcf}/{c}{rv},"NM")', PCT)
        prev = c
    box(d, I0, fm, 1, LASTX)

    # ---- discounting & TV
    tn_raw = cfg.get("term_norm")
    tn = (dict(tn_raw) if isinstance(tn_raw, dict) else {}) if tn_raw else None
    has_tn = tn is not None
    tn_mode = tn.get("mode", "capex") if has_tn else None
    tn_norm_nwc = tn.get("norm_nwc", True) if has_tn else False
    tn_has_tw = bool(has_tn and (tn.get("term_erp") is not None or tn.get("term_beta") is not None))
    D0 = fm + 2
    section(d, D0, "DISCOUNTING & TERMINAL VALUE", "A", LX)
    hdr(d, D0 + 1, [""] + [None] * 4 + cfg["years"])
    per, dfr = D0 + 2, D0 + 3
    if bs_date:
        ywt, pv = D0 + 4, D0 + 5
        label(d, f"A{ywt}", "Cash flow weight (Year 1 prorated from BS date)")
    else:
        ywt, pv = None, D0 + 4
    label(d, f"A{per}", "Discount period (mid-year, from valuation date)"); label(d, f"A{dfr}", "Discount factor")
    label(d, f"A{pv}", f"PV of unlevered FCF ({mu})", bold=True)
    T = pv + 2
    if has_tn:
        tv = dict(wacc=T, twacc=T + 1, g=T + 2, exitm=T + 3, tda=T + 4, tcx=T + 5, tnopat=T + 6,
                  tfcf=T + 7, tvp=T + 8, tve=T + 9, wt=T + 10, tvb=T + 11, tvdf=T + 12, pvtv=T + 13)
    else:
        tv = dict(wacc=T, g=T + 1, exitm=T + 2, tfcf=T + 3, tvp=T + 4, tve=T + 5, wt=T + 6, tvb=T + 7, tvdf=T + 8, pvtv=T + 9)
    W, G, X = f"$C${tv['wacc']}", f"$C${tv['g']}", f"$C${tv['exitm']}"
    TW = f"$C${tv['twacc']}" if has_tn else W
    for k, c in enumerate(P):
        if bs_date:
            if k == 0:
                put(d, f"{c}{per}", f"=IF($C${R['bs_dt']}>DATE({cfg['base_fye']}),MAX(0,(($C${R['bs_dt']}+DATE({cfg['base_fye']})+365)/2-$C${R['vd']})/365),MAX(0,{STUB}+0.5))", "0.00")
            else:
                put(d, f"{c}{per}", f"=MAX(0,{STUB}+0.5+{k})", "0.00")
            put(d, f"{c}{ywt}", f"=$C${R['y1_wt']}" if k == 0 else 1, "0.000")
            put(d, f"{c}{dfr}", f"=1/(1+{W})^{c}{per}", "0.000")
            put(d, f"{c}{pv}", f"={c}{fcf}*{c}{ywt}*{c}{dfr}", USD, bold=True)
        else:
            put(d, f"{c}{per}", f"=MAX(0,{STUB}+0.5+{k})" if k > 0 else f"=MAX(0,{STUB}+0.5)", "0.00")
            put(d, f"{c}{dfr}", f"=1/(1+{W})^{c}{per}", "0.000")
            put(d, f"{c}{pv}", f"={c}{fcf}*{c}{dfr}", USD, bold=True)
    if has_tn:
        if tn_mode == "capex":
            tda_f, tcx_f = f"={LASTC}{cx}", f"={LASTC}{cx}"
        elif tn_mode == "da":
            tda_f, tcx_f = f"={LASTC}{da}", f"={LASTC}{da}"
        elif tn_mode == "mid":
            tda_f = f"=AVERAGE({LASTC}{da},{LASTC}{cx})"
            tcx_f = f"=AVERAGE({LASTC}{da},{LASTC}{cx})"
        elif tn_mode == "explicit" or ("da_pct" in tn and "cx_pct" in tn):
            tda_f = f"={LASTC}{rv}*{tn['da_pct']}"
            tcx_f = f"={LASTC}{rv}*{tn['cx_pct']}"
        else:
            raise ValueError(f"unknown term_norm mode {tn_mode!r}")
        tfcf_f = (f"=(C{tv['tnopat']}+C{tv['tda']}-C{tv['tcx']})*(1+C{tv['g']})-{LASTC}{rv}*C{tv['g']}*{LASTC}{sNWC}"
                  if tn_norm_nwc else f"=(C{tv['tnopat']}+C{tv['tda']}-C{tv['tcx']}-{LASTC}{nwc})*(1+C{tv['g']})")
        items = [("wacc", "WACC (CAPM + case premium)", f"=WACC!C25+F{sPREM}", PCT),
                 ("twacc", "Terminal WACC (perpetuity denominator)", f"=WACC!C31+F{sPREM}" if tn_has_tw else f"=C{tv['wacc']}", PCT),
                 ("g", "Terminal growth rate", f"=F{sG}", PCT), ("exitm", "Exit EV / EBITDA multiple", f"=F{sEXIT}", MULT),
                 ("tda", f"Terminal steady-state D&A ({mu})", tda_f, USD),
                 ("tcx", f"Terminal steady-state CapEx ({mu})", tcx_f, USD),
                 ("tnopat", f"Terminal normalized Year-N NOPAT ({mu})", f"=({LASTC}{ebitda}-C{tv['tda']})-MAX(0,({LASTC}{ebitda}-C{tv['tda']})*$F${sTAX})", USD),
                 ("tfcf", f"Terminal-year normalized FCF x (1+g) ({mu})", tfcf_f, USD),
                 ("tvp", f"Terminal value — perpetuity growth ({mu})", f"=C{tv['tfcf']}/(C{tv['twacc']}-C{tv['g']})", USD),
                 ("tve", f"Terminal value — exit multiple ({mu})", f"=MAX(0,{LASTC}{ebitda})*C{tv['exitm']}", USD),
                 ("tvb", f"Blended terminal value ({mu})", f"=C{tv['wt']}*C{tv['tve']}+(1-C{tv['wt']})*C{tv['tvp']}", USD),
                 ("tvdf", f"TV discount factor (end of {cfg['years'][-1]})", f"=1/(1+C{tv['wacc']})^(C{R['stub']}+{N})", "0.000"),
                 ("pvtv", f"PV of terminal value ({mu})", f"=C{tv['tvb']}*C{tv['tvdf']}", USD)]
    else:
        items = [("wacc", "WACC (CAPM + case premium)", f"=WACC!C25+F{sPREM}", PCT),
                 ("g", "Terminal growth rate", f"=F{sG}", PCT), ("exitm", "Exit EV / EBITDA multiple", f"=F{sEXIT}", MULT),
                 ("tfcf", f"Terminal-year FCF x (1+g) ({mu})", f"={LASTC}{fcf}*(1+C{tv['g']})", USD),
                 ("tvp", f"Terminal value — perpetuity growth ({mu})", f"=C{tv['tfcf']}/(C{tv['wacc']}-C{tv['g']})", USD),
                 ("tve", f"Terminal value — exit multiple ({mu})", f"=MAX(0,{LASTC}{ebitda})*C{tv['exitm']}", USD),
                 ("tvb", f"Blended terminal value ({mu})", f"=C{tv['wt']}*C{tv['tve']}+(1-C{tv['wt']})*C{tv['tvp']}", USD),
                 ("tvdf", f"TV discount factor (end of {cfg['years'][-1]})", f"=1/(1+C{tv['wacc']})^(C{R['stub']}+{N})", "0.000"),
                 ("pvtv", f"PV of terminal value ({mu})", f"=C{tv['tvb']}*C{tv['tvdf']}", USD)]
    for key, lab_, f, fmt in items:
        label(d, f"A{tv[key]}", lab_, bold=key in ("tvb", "pvtv"))
        put(d, f"C{tv[key]}", f, fmt, color=GREEN if "WACC!" in f else BLACK, bold=key in ("tvb", "pvtv"))
    label(d, f"A{tv['wt']}", "Weight on exit-multiple method")
    inp(d, f"C{tv['wt']}", 0.5, "ASSUMPTION: 50/50 blend of perpetuity-growth and exit-multiple terminal values; per-method prices shown in the summary.", PCT)
    box(d, D0, tv["pvtv"], 1, LASTX)
    TVDF, WT = f"$C${tv['tvdf']}", f"$C${tv['wt']}"

    # ---- valuation summary
    V0 = tv["pvtv"] + 2
    section(d, V0, "VALUATION SUMMARY — INTRINSIC VALUE TODAY", "A", LX)
    v = {k: V0 + 1 + i for i, k in enumerate(["spv", "pvtv", "ev", "tvpct", "nc", "eq", "sh", "px", "cur", "up", "_", "pp", "pe", "ig", "im", "trr", "ronic"])}
    eq_x = hcut(f"C{v['ev']}+C{v['nc']}")
    pp_x = hcut(f"C{v['spv']}+C{tv['tvp']}*C{tv['tvdf']}+C{v['nc']}")
    pe_x = hcut(f"C{v['spv']}+C{tv['tve']}*C{tv['tvdf']}+C{v['nc']}")
    trr_f = (f'=IF(C{tv["tnopat"]}>0,1-C{tv["tfcf"]}/(C{tv["tnopat"]}*(1+C{tv["g"]})),"NM")'
             if has_tn else f'=IF({LASTC}{nopat}>0,1-{LASTC}{fcf}/{LASTC}{nopat},"NM")')
    vs = [("spv", f"Sum of PV of FCFs ({cfg['years'][0]}-{cfg['years'][-1]}) ({mu})", f"=SUM(F{pv}:{LASTC}{pv})", USD),
          ("pvtv", f"PV of terminal value ({mu})", f"=C{tv['pvtv']}", USD),
          ("ev", f"Enterprise value ({mu})", f"=C{v['spv']}+C{v['pvtv']}", USD),
          ("tvpct", "  Terminal value as % of EV", f'=IFERROR(C{v["pvtv"]}/C{v["ev"]},"NM")', PCT),
          ("nc", f"(+) Net cash / (-) net debt ({mu})", f"={NC}", USD),
          ("eq", f"Equity value ({mu}, {FLOOR_LAB})", f"=MAX({FLOOR},{eq_x})", USD),
          ("sh", f"Fully diluted shares ({su})", f"={FD}", sh_fmt),
          ("px", "IMPLIED VALUE PER SHARE — TODAY", "=" + per_share(f"C{v['eq']}", f"C{v['sh']}"), ps_fmt),
          ("cur", "Current share price", f"={PX}", ps_fmt),
          ("up", "Implied upside / (downside)", f"=C{v['px']}/C{v['cur']}-1", PCT),
          ("pp", "  Implied price — perpetuity method only", "=" + per_share(f"MAX({FLOOR},{pp_x})", f"C{v['sh']}"), ps_fmt),
          ("pe", "  Implied price — exit-multiple method only", "=" + per_share(f"MAX({FLOOR},{pe_x})", f"C{v['sh']}"), ps_fmt),
          ("ig", "  Perpetuity growth implied by exit multiple",
           (f'=IFERROR((C{tv["tve"]}*C{tv["twacc"]}-(C{tv["tnopat"]}+C{tv["tda"]}-C{tv["tcx"]}))/(C{tv["tve"]}+(C{tv["tnopat"]}+C{tv["tda"]}-C{tv["tcx"]})-{LASTC}{rv}*{LASTC}{sNWC}),"NM")'
            if (has_tn and tn_norm_nwc) else
            f'=IFERROR((C{tv["tve"]}*C{tv["twacc"]}-(C{tv["tnopat"]}+C{tv["tda"]}-C{tv["tcx"]}-{LASTC}{nwc}))/(C{tv["tve"]}+(C{tv["tnopat"]}+C{tv["tda"]}-C{tv["tcx"]}-{LASTC}{nwc})),"NM")'
            if has_tn else
            f'=IFERROR((C{tv["tve"]}*C{tv["wacc"]}-{LASTC}{fcf})/(C{tv["tve"]}+{LASTC}{fcf}),"NM")'), PCT),
          ("im", "  EV/EBITDA implied by perpetuity TV", f'=IF({LASTC}{ebitda}>0,C{tv["tvp"]}/{LASTC}{ebitda},"NM")', MULT),
          ("trr", "  Terminal reinvestment rate (1 - FCF/NOPAT)", trr_f, PCT),
          ("ronic", "  Implied terminal RONIC (g / reinvestment rate)", f'=IF(AND(ISNUMBER(C{v["trr"]}),C{v["trr"]}>0,C{tv["g"]}>0),C{tv["g"]}/C{v["trr"]},"NM")', PCT)]
    for key, lab_, f, fmt in vs:
        kb = key in ("ev", "eq", "px", "up")
        label(d, f"A{v[key]}", lab_, bold=kb)
        put(d, f"C{v[key]}", f, fmt, bold=kb, fill=OUTF if key in ("px", "up") else None)
    box(d, V0, v["ronic"], 1, LASTX)

    # ---- future price outlook
    F0 = v["ronic"] + 2
    section(d, F0, f"PRICE OUTLOOK — IMPLIED SHARE VALUE AT END OF {cfg['years'][-1]}", "A", LX)
    f = {k: F0 + 1 + i for i, k in enumerate(["cum", "ncf", "eqf", "pxf", "cagr", "split"])}
    eqf_x = hcut(f"C{tv['tvb']}+C{f['ncf']}")
    fpp_x, fpe_x = hcut(f"C{tv['tvp']}+C{f['ncf']}"), hcut(f"C{tv['tve']}+C{f['ncf']}")
    fy = [("cum", f"Cumulative unlevered FCF ({cfg['years'][0]}-{cfg['years'][-1]}) ({mu})", (f"=SUMPRODUCT(F{fcf}:{LASTC}{fcf},F{ywt}:{LASTC}{ywt})" if bs_date else f"=SUM(F{fcf}:{LASTC}{fcf})"), USD),
          ("ncf", f"Projected net cash / (debt), end {cfg['years'][-1]} ({mu})", f"={NC}+C{f['cum']}", USD),
          ("eqf", f"Equity value = blended TV + net cash ({mu}, floored at zero)", f"=MAX(0,{eqf_x})", USD),
          ("pxf", f"IMPLIED SHARE PRICE — END OF {cfg['years'][-1]}", "=" + per_share(f"C{f['eqf']}", FD), ps_fmt),
          ("cagr", "Implied annualized return from today", f'=IF(C{f["pxf"]}>0,(C{f["pxf"]}/{PX})^(1/({STUB}+{N}))-1,-1)', PCT),
          ("split", f"  {cfg['years'][-1]} price — perpetuity / exit-multiple only",
           f'=TEXT({per_share(f"MAX(0,{fpp_x})", FD)},"{split_ps_fmt}")&" / "&TEXT({per_share(f"MAX(0,{fpe_x})", FD)},"{split_ps_fmt}")', None)]
    for key, lab_, fm_, fmt in fy:
        kb = key in ("pxf", "cagr")
        label(d, f"A{f[key]}", lab_, bold=kb)
        put(d, f"C{f[key]}", fm_, fmt, bold=kb, fill=OUTF if kb else None)
    put(d, f"E{f['pxf']}", "Ignores interest on cash/debt, future dilution and NOL shields; holds today's diluted share count. Negative cumulative FCF implies external funding (dilution).", align=LEFT)
    box(d, F0, f["split"], 1, LASTX)

    # ---- cross-check
    X0 = f["split"] + 2
    section(d, X0, f"CROSS-CHECK VS PEERS (from {cfg['ticker']}_Comps_{cfg['date']}.xlsx)", "A", LX)
    label(d, f"A{X0+1}", "Peer median EV / LTM revenue")
    inp(d, f"C{X0+1}", round(med_evrev, 2) if med_evrev else "n/a", f"Source: {cfg['ticker']}_Comps_{cfg['date']}.xlsx, Valuation Multiples median.", MULT)
    label(d, f"A{X0+2}", f"Peer median EV / LTM EBITDA (positive-EBITDA peers only, n={n_eveb})")
    inp(d, f"C{X0+2}", round(med_eveb, 2) if med_eveb else "NM", f"Source: {cfg['ticker']}_Comps_{cfg['date']}.xlsx; median over peers with positive EBITDA only.", MULT)
    label(d, f"A{X0+3}", f"DCF implied EV / {cfg['base_label']} revenue")
    put(d, f"C{X0+3}", f'=IFERROR(C{v["ev"]}/E{rv},"NM")', MULT)
    label(d, f"A{X0+4}", f"Market EV / {cfg['base_label']} revenue (today)")
    put(d, f"C{X0+4}", f'=IFERROR(({PX}*{FD}-{NC})/E{rv},"NM")', MULT)
    label(d, f"A{X0+5}", f"Market EV / {cfg['years'][-1]} EBITDA (selected case)")
    put(d, f"C{X0+5}", f'=IF({LASTC}{ebitda}>0,({PX}*{FD}-{NC})/{LASTC}{ebitda},"NM")', MULT)
    box(d, X0, X0 + 5, 1, LASTX)

    # ---- reverse DCF & model-risk flags (strictly before Sensitivity 1)
    _diag = analyze_cfg(cfg)
    _rd = _diag["reverse_dcf"]
    _ql = _diag["model_risk"]
    _dpct = '+0.0%;-0.0%;0.0%'
    RD0 = X0 + 7
    section(d, RD0, "REVERSE DCF — MARKET-IMPLIED EXPECTATIONS (BASE CASE)", "A", LX)
    r_mev, r_bc, r_imp, r_gap, r_dm = RD0 + 1, RD0 + 2, RD0 + 3, RD0 + 4, RD0 + 5
    label(d, f"A{r_mev}", f"Market-implied Enterprise Value ({mu})")
    put(d, f"C{r_mev}", f"=C{R['px']}*C{R['fd']}-C{R['nc']}", USD)
    label(d, f"A{r_bc}", f"Selected-case {N}-year revenue CAGR")
    put(d, f"C{r_bc}", f'=IFERROR(({LASTC}{rv}/E{rv})^(1/{N})-1,"NM")', PCT)
    _rd_note = (
        f"Reverse DCF solver (Base case margins & WACC): status={_rd['status']}, mode={_rd['mode']}, "
        f"solved dr={_rd['implied_dr']}, verify_px={_rd['verify_px']} vs target price={cfg['price']}."
    )
    if _rd["implied_cagr"] is not None:
        label(d, f"A{r_imp}", f"Market-implied {N}-year revenue CAGR (at Base margins/WACC)", bold=True)
        put(d, f"C{r_imp}", _rd["implied_cagr"], PCT, bold=True, fill=OUTF, note=_rd_note)
        label(d, f"A{r_gap}", "Growth gap: Market-implied minus Selected CAGR (pp)")
        put(d, f"C{r_gap}", f'=IF(AND(ISNUMBER(C{r_imp}),ISNUMBER(C{r_bc})),C{r_imp}-C{r_bc},"NM")', _dpct)
    elif _rd["mode"] == "abs" and _rd["implied_rev_scale"] is not None:
        label(d, f"A{r_imp}", "Market-implied revenue scale vs Base plan", bold=True)
        put(d, f"C{r_imp}", _rd["implied_rev_scale"], MULT, bold=True, fill=OUTF, note=_rd_note)
        label(d, f"A{r_gap}", "Growth gap: Market-implied minus Selected CAGR (pp)")
        put(d, f"C{r_gap}", "NM", None, note="CAGR is NM when base-year revenue is zero or non-positive.")
    else:
        label(d, f"A{r_imp}", f"Market-implied {N}-year revenue CAGR (at Base margins/WACC)", bold=True)
        put(d, f"C{r_imp}", "NM", None, bold=True, fill=OUTF, note=_rd_note)
        label(d, f"A{r_gap}", "Growth gap: Market-implied minus Selected CAGR (pp)")
        put(d, f"C{r_gap}", "NM", None, note=_rd_note)
    label(d, f"A{r_dm}", "Market-implied EBIT margin shift vs Base (at Base revenue)")
    if _rd["implied_margin_shift"] is not None:
        put(d, f"C{r_dm}", _rd["implied_margin_shift"], _dpct,
            note="Constant pp shift to gross/EBIT margin in every projection year needed to match current share price.")
    else:
        put(d, f"C{r_dm}", "NM", None, note="Outside +/-40pp search range.")
    box(d, RD0, r_dm, 1, LASTX)

    Q0 = r_dm + 2
    section(d, Q0, "MODEL RISK CHECKS (from this forecast, not reported results)", "A", LX)
    q_nd, q_ic, q_fc, q_sp, q_gr = Q0 + 1, Q0 + 2, Q0 + 3, Q0 + 4, Q0 + 5
    _end3 = CL(min(5 + N, 8))
    label(d, f"A{q_nd}", "Net debt / Year-1 EBITDA (negative = net cash)")
    put(d, f"C{q_nd}", f'=IF(F{ebitda}>0,-{NC}/F{ebitda},"NM")', MULT)
    label(d, f"A{q_ic}", "Est. interest coverage (Year-1 EBIT / Debt × kd)")
    put(d, f"C{q_ic}", f'=IF(C{R["debt"]}=0,"No debt",IF(WACC!C10>0,F{ebit}/(C{R["debt"]}*WACC!C10),"NM"))', MULT)
    label(d, f"A{q_fc}", "Year 1–3 FCF / EBITDA conversion")
    put(d, f"C{q_fc}", f'=IF(SUM(F{ebitda}:{_end3}{ebitda})>0,SUM(F{fcf}:{_end3}{fcf})/SUM(F{ebitda}:{_end3}{ebitda}),"NM")', PCT)
    label(d, f"A{q_sp}", "Perpetuity vs Exit-multiple valuation spread (% of Base)")
    put(d, f"C{q_sp}", f'=IF(C{v["px"]}>0,ABS(C{v["pp"]}-C{v["pe"]})/C{v["px"]},"NM")', PCT)
    label(d, f"A{q_gr}", "Model-risk flags (count)", bold=True)
    put(d, f"C{q_gr}", len(_ql["flags"]), None, bold=True, fill=OUTF)
    put(d, f"E{q_gr}", ", ".join(_ql["flags"]) if _ql["flags"] else "No flags", align=LEFT)
    box(d, Q0, q_gr, 1, LASTX)
    Q_end = q_gr

    # ---- sensitivity tables
    has_kd_spread = cfg["wacc"].get("kd_spread") is not None

    def fcf_terms(dr, dm, wacc, g):
        """Full DCF recalculation string (implied price) with revenue shift dr and EBIT-margin shift dm."""
        Rexpr = []
        for k, c in enumerate(P):
            if rev_abs:
                Rexpr.append(f"(${c}${sREV}*(1+{dr}))")
            else:
                Rexpr.append("($E$%d*%s)" % (rv, "*".join(f"(1+${pc}${sREV}+{dr})" for pc in P[:k + 1])))
        parts, last_fcf, last_ebitda, last_rt, last_dax, last_cxx, last_nwc = [], None, None, None, None, None, None
        for k, c in enumerate(P):
            Rt = Rexpr[k]; Rp = f"$E${rv}" if k == 0 else Rexpr[k - 1]
            ox = "+".join(f"${c}${s}" for s in sO)
            opex = f"({ox})" if opex_abs else f"{Rt}*({ox})"
            dax = f"${c}${sDA}" if cap_abs else f"{Rt}*${c}${sDA}"
            cxx = f"${c}${sCX}" if cap_abs else f"{Rt}*${c}${sCX}"
            eb = f"({Rt}*(${c}${sGM}+{dm})-{opex})"
            e = f"({eb}-{dax})"
            tax_e = (f"MAX(0,({e}-MIN(MAX(0,{e})*{nol_cap},${c}${nol_u}))*$F${sTAX})"
                     if has_nol else f"MAX(0,{e}*$F${sTAX})")
            nwc_e = f"({Rt}-{Rp})*${c}${sNWC}"
            fc = f"({e}-{tax_e}+{dax}-{cxx}-{nwc_e})"
            wt_e = f"*$C${R['y1_wt']}" if (bs_date and k == 0) else ""
            parts.append(f"{fc}{wt_e}/(1+{wacc})^${c}${per}")
            last_fcf, last_ebitda, last_rt, last_dax, last_cxx, last_nwc = fc, eb, Rt, dax, cxx, nwc_e
        if has_tn:
            if tn_mode == "capex":
                t_da_x, t_cx_x = last_cxx, last_cxx
            elif tn_mode == "da":
                t_da_x, t_cx_x = last_dax, last_dax
            elif tn_mode == "mid":
                t_da_x = f"AVERAGE({last_dax},{last_cxx})"
                t_cx_x = f"AVERAGE({last_dax},{last_cxx})"
            else:
                t_da_x = f"{last_rt}*{tn['da_pct']}"
                t_cx_x = f"{last_rt}*{tn['cx_pct']}"
            t_eb = f"({last_ebitda}-{t_da_x})"
            t_nopat = f"({t_eb}-MAX(0,{t_eb}*$F${sTAX}))"
            tfcf_x = (f"(({t_nopat}+{t_da_x}-{t_cx_x})*(1+{g})-{last_rt}*{g}*${LASTC}${sNWC})"
                      if tn_norm_nwc else f"(({t_nopat}+{t_da_x}-{t_cx_x}-{last_nwc})*(1+{g}))")
            tvp_x = f"{tfcf_x}/({TW}-{g})"
        else:
            tvp_x = f"{last_fcf}*(1+{g})/({wacc}-{g})"
        tvx = f"({WT}*MAX(0,{last_ebitda})*{X}+(1-{WT})*{tvp_x})"
        inner = "+".join(parts) + f"+{tvx}/(1+{wacc})^({STUB}+{N})+{NC}"
        return "=" + per_share(f"MAX({FLOOR},{hcut(inner)})", FD)

    def t1(rw, cg, tw_override=None):
        fcf_sum = (f"SUMPRODUCT($F${fcf}:${LASTC}${fcf}*$F${ywt}:${LASTC}${ywt}/(1+{rw})^$F${per}:${LASTC}${per})"
                   if bs_date else f"SUMPRODUCT($F${fcf}:${LASTC}${fcf}/(1+{rw})^$F${per}:${LASTC}${per})")
        if has_tn:
            tw_eff = tw_override if tw_override is not None else f"({TW}+({rw}-{W}))"
            tfcf_e = (f"(($C${tv['tnopat']}+$C${tv['tda']}-$C${tv['tcx']})*(1+{cg})-${LASTC}${rv}*{cg}*${LASTC}${sNWC})"
                      if tn_norm_nwc else f"(($C${tv['tnopat']}+$C${tv['tda']}-$C${tv['tcx']}-${LASTC}${nwc})*(1+{cg}))")
            tvp_e = f"{tfcf_e}/({tw_eff}-{cg})"
        else:
            tvp_e = f"${LASTC}${fcf}*(1+{cg})/({rw}-{cg})"
        inner = f"{fcf_sum}+({WT}*MAX(0,${LASTC}${ebitda})*{X}+(1-{WT})*{tvp_e})/(1+{rw})^({STUB}+{N})+{NC}"
        return "=" + per_share(f"MAX({FLOOR},{hcut(inner)})", FD)

    def t3(rb, cr):
        kd_at = f"(({cr}+WACC!$E$10)*(1-WACC!$C$11))" if has_kd_spread else "WACC!$C$12"
        wacc = f"(({cr}+{rb}*WACC!$C$6)*WACC!$B$22+{kd_at}*WACC!$B$23+$F${sPREM})"
        if tn_has_tw:
            tbeta_e = f"(WACC!$C$28+({rb}-WACC!$C$5))"
            tw_e = f"(({cr}+{tbeta_e}*WACC!$C$29)*WACC!$B$22+{kd_at}*WACC!$B$23+$F${sPREM})"
            return t1(wacc, G, tw_override=tw_e)
        return t1(wacc, G)

    def sens(top, title, rlab, clab, raxis, caxis, fn, rfmt, cfmt):
        section(d, top, title, "A", "G")
        put(d, f"A{top+1}", f"Rows: {rlab}  |  Columns: {clab}  |  Output: implied value per share today", align=LEFT)
        h = top + 2; put(d, f"B{h}", "", fill=LIGHT)
        for j, fx in enumerate(caxis):
            put(d, f"{CL(3+j)}{h}", fx, cfmt, bold=True, fill=LIGHT)
        for i, fx in enumerate(raxis):
            rr = h + 1 + i
            put(d, f"B{rr}", fx, rfmt, bold=True, fill=LIGHT)
            for j in range(5):
                col = CL(3 + j); ctr = i == 2 and j == 2
                put(d, f"{col}{rr}", fn(f"$B{rr}", f"{col}${h}"), ps_fmt, bold=ctr, fill=OUTF if ctr else None)
        box(d, top, h + 5, 1, 7)
        return h + 5

    st = [-2, -1, 0, 1, 2]
    ax = lambda base, step: [f"={base}{'+' if s > 0 else ''}{s*step:g}" if s else f"={base}" for s in st]
    s1 = Q_end + 2
    e1 = sens(s1, "SENSITIVITY 1 — WACC vs TERMINAL GROWTH", "WACC", "Terminal growth", ax(W, 0.01), ax(G, 0.005), t1, PCT, PCT)
    s2_top = e1 + 2
    s2_h = s2_top + 2
    use_s2_sheet = has_nol or bool(clm_rows)
    if use_s2_sheet:
        sn_name = "Sens2_NOL" if has_nol else "Sens2"
        sn = wb.create_sheet(sn_name)
        put(sn, "A1", "Dynamic Sensitivity 2 schedules (5x5 grid; keeps formulas compact for NOL & contingent claims)", bold=True, align=LEFT)
        sn_map = {}
        floor_d = f"DCF!{FLOOR}" if FLOOR != "0" else "0"
        hcut_d = (lambda x: f"({x})*(1-DCF!{HC})") if HC else (lambda x: x)
        ps_d = (lambda x: "MIN(" + ",".join(f"({x})*DCF!$C${rr_}+DCF!$D${rr_}" for rr_ in clm_rows) + ")") if clm_rows else (lambda x: f"{x}/DCF!{FD}")
        for i in range(5):
            for j in range(5):
                b0 = 3 + (i * 5 + j) * 8
                r_ax = f"DCF!$B{s2_h + 1 + i}"
                c_ax = f"DCF!{CL(3 + j)}${s2_h}"
                for off, nm in enumerate(("Rev", "EBITDA", "EBIT", "Open NOL", "NOL used", "Close NOL", "FCF")):
                    label(sn, f"A{b0+off}", f"({i},{j}) {nm}")
                for k, c in enumerate(P):
                    prev_c = P[k - 1] if k > 0 else None
                    if rev_abs:
                        sn[f"{c}{b0}"].value = f"=DCF!{c}${sREV}*(1+{r_ax})"
                    else:
                        sn[f"{c}{b0}"].value = (f"=DCF!$E${rv}*(1+DCF!{c}${sREV}+{r_ax})" if k == 0
                                                else f"={prev_c}{b0}*(1+DCF!{c}${sREV}+{r_ax})")
                    ox_d = "+".join(f"DCF!${c}${s}" for s in sO)
                    opex_d = f"({ox_d})" if opex_abs else f"{c}{b0}*({ox_d})"
                    da_d = f"DCF!${c}${sDA}" if cap_abs else f"{c}{b0}*DCF!${c}${sDA}"
                    cx_d = f"DCF!${c}${sCX}" if cap_abs else f"{c}{b0}*DCF!${c}${sCX}"
                    rp_d = f"DCF!$E${rv}" if k == 0 else f"{prev_c}{b0}"
                    nwc_d = f"({c}{b0}-{rp_d})*DCF!${c}${sNWC}"
                    sn[f"{c}{b0+1}"].value = f"={c}{b0}*(DCF!${c}${sGM}+{c_ax})-{opex_d}"
                    sn[f"{c}{b0+2}"].value = f"={c}{b0+1}-{da_d}"
                    if has_nol:
                        sn[f"{c}{b0+3}"].value = f"=DCF!$C${R['nol0']}" if k == 0 else f"={prev_c}{b0+5}"
                        sn[f"{c}{b0+4}"].value = f"=MIN({nol_cap}*MAX(0,{c}{b0+2}),{c}{b0+3})"
                        sn[f"{c}{b0+5}"].value = f"={c}{b0+3}-{c}{b0+4}+MAX(0,-{c}{b0+2})"
                        sn[f"{c}{b0+6}"].value = f"={c}{b0+2}-MAX(0,({c}{b0+2}-{c}{b0+4})*DCF!$F${sTAX})+{da_d}-{cx_d}-{nwc_d}"
                    else:
                        sn[f"{c}{b0+6}"].value = f"={c}{b0+2}-MAX(0,{c}{b0+2}*DCF!$F${sTAX})+{da_d}-{cx_d}-{nwc_d}"
                fcf_pv = (f"SUMPRODUCT(F{b0+6}:{LASTC}{b0+6}*DCF!$F${ywt}:${LASTC}${ywt}/(1+DCF!{W})^DCF!$F${per}:${LASTC}${per})"
                          if bs_date else f"SUMPRODUCT(F{b0+6}:{LASTC}{b0+6}/(1+DCF!{W})^DCF!$F${per}:${LASTC}${per})")
                last_eb = f"{LASTC}{b0+1}"
                last_rt = f"{LASTC}{b0}"
                last_da = f"DCF!${LASTC}${sDA}" if cap_abs else f"{last_rt}*DCF!${LASTC}${sDA}"
                last_cx = f"DCF!${LASTC}${sCX}" if cap_abs else f"{last_rt}*DCF!${LASTC}${sCX}"
                prev_l = f"DCF!$E${rv}" if N == 1 else f"{P[-2]}{b0}"
                last_nwc = f"({last_rt}-{prev_l})*DCF!${LASTC}${sNWC}"
                if has_tn:
                    if tn_mode == "capex":
                        t_da_d, t_cx_d = last_cx, last_cx
                    elif tn_mode == "da":
                        t_da_d, t_cx_d = last_da, last_da
                    elif tn_mode == "mid":
                        t_da_d = f"AVERAGE({last_da},{last_cx})"
                        t_cx_d = f"AVERAGE({last_da},{last_cx})"
                    else:
                        t_da_d = f"{last_rt}*{tn['da_pct']}"
                        t_cx_d = f"{last_rt}*{tn['cx_pct']}"
                    t_eb_d = f"({last_eb}-{t_da_d})"
                    t_nopat_d = f"({t_eb_d}-MAX(0,{t_eb_d}*DCF!$F${sTAX}))"
                    tfcf_d = (f"(({t_nopat_d}+{t_da_d}-{t_cx_d})*(1+DCF!{G})-{last_rt}*DCF!{G}*DCF!${LASTC}${sNWC})"
                              if tn_norm_nwc else f"(({t_nopat_d}+{t_da_d}-{t_cx_d}-{last_nwc})*(1+DCF!{G}))")
                    tvp_d = f"{tfcf_d}/(DCF!{TW}-DCF!{G})"
                else:
                    tvp_d = f"{LASTC}{b0+6}*(1+DCF!{G})/(DCF!{W}-DCF!{G})"
                tvx_d = f"(DCF!{WT}*MAX(0,{last_eb})*DCF!{X}+(1-DCF!{WT})*{tvp_d})"
                inner_d = f"{fcf_pv}+{tvx_d}/(1+DCF!{W})^(DCF!{STUB}+{N})+DCF!{NC}"
                put(sn, f"D{b0+6}", f"=MAX({floor_d},{hcut_d(inner_d)})", USD)
                put(sn, f"C{b0+6}", "=" + ps_d(f"D{b0+6}"), ps_fmt, bold=True)
                sn_map[(f"$B{s2_h + 1 + i}", f"{CL(3 + j)}${s2_h}")] = f"={sn_name}!C{b0+6}"
        sn.column_dimensions["A"].width = 20
        sn.column_dimensions["C"].width = 14
        sn.column_dimensions["D"].width = 14
        s2_fn = lambda a, b_: sn_map[(a, b_)]
    else:
        s2_fn = lambda a, b_: fcf_terms(a, b_, W, G)
    if rev_abs:
        e2 = sens(s2_top, "SENSITIVITY 2 — REVENUE LEVEL vs EBIT MARGIN (shift applied to every projection year)",
                  "Revenue vs. plan (%)", "Δ EBIT margin (pp)", [s * 0.20 for s in st], [s * 0.025 for s in st],
                  s2_fn, '+0%;-0%;0%', '+0.0%;-0.0%;0.0%')
    else:
        e2 = sens(s2_top, "SENSITIVITY 2 — REVENUE GROWTH vs EBIT MARGIN (shift applied to every projection year)",
                  "Δ revenue growth (pp/yr)", "Δ EBIT margin (pp)", [s * cfg.get("g_step", 0.05) for s in st], [s * 0.025 for s in st],
                  s2_fn, '+0%;-0%;0%', '+0.0%;-0.0%;0.0%')
    for rr in range(e2 - 4, e2 + 1):
        d[f"B{rr}"].font = Font(name=FONT, bold=True, color=BLUE)
    for col in "CDEFG":
        d[f"{col}{e2-5}"].font = Font(name=FONT, bold=True, color=BLUE)
    e3 = sens(e2 + 2, "SENSITIVITY 3 — BETA vs RISK-FREE RATE", "Beta", "Risk-free rate",
              ax("WACC!$C$5", 0.2), ax("WACC!$C$4", 0.005), t3, "0.00", PCT)
    d.column_dimensions["A"].width = 50; d.column_dimensions["B"].width = 12
    for k in range(3, LASTX + 1): d.column_dimensions[CL(k)].width = 13
    d.freeze_panes = "B4"

    # ---- WACC sheet
    wc = cfg["wacc"]
    put(w, "A1", f"{cfg['name']} ({cfg['ticker']}) — Weighted Average Cost of Capital", bold=True, align=LEFT, size=14)
    section(w, 3, "COST OF EQUITY (CAPM)", "A", "D")
    label(w, "A4", rf_label)
    inp(w, "C4", cfg.get("rf", RF_USD), cfg.get("rf_note", RF_USD_NOTE), PCT)
    label(w, "A5", "Beta (levered)"); inp(w, "C5", wc["beta"], wc["beta_note"], "0.00")
    label(w, "A6", "Equity risk premium"); inp(w, "C6", cfg.get("erp", ERP), cfg.get("erp_note", ERP_NOTE), PCT)
    label(w, "A7", "Cost of equity", bold=True); put(w, "C7", "=C4+C5*C6", PCT, bold=True)
    section(w, 9, "COST OF DEBT", "A", "D")
    label(w, "A10", "Pre-tax cost of debt")
    if wc.get("kd_spread") is not None:
        put(w, "C10", "=C4+E10", PCT)
        label(w, "D10", "Credit spread over Rf")
        inp(w, "E10", wc["kd_spread"], wc.get("kd_note", "ASSUMPTION: credit spread over risk-free rate."), PCT)
    else:
        inp(w, "C10", wc["kd"], wc["kd_note"], PCT)
    label(w, "A11", "Tax rate"); put(w, "C11", f"=DCF!F{sTAX}", PCT, color=GREEN)
    label(w, "A12", "After-tax cost of debt", bold=True); put(w, "C12", "=C10*(1-C11)", PCT, bold=True)
    section(w, 14, f"CAPITAL STRUCTURE (market values, {mu})", "A", "D")
    label(w, "A15", "Share price"); put(w, "C15", f"=DCF!C{R['px']}", ps_fmt, color=GREEN)
    label(w, "A16", f"Fully diluted shares ({su})"); put(w, "C16", f"=DCF!C{R['fd']}", sh_fmt, color=GREEN)
    label(w, "A17", "Equity market value"); put(w, "C17", "=C15*C16", USD)
    label(w, "A18", "Total debt"); put(w, "C18", f"=DCF!C{R['debt']}", USD, color=GREEN)
    label(w, "A19", "Total capital (gross-debt basis)"); put(w, "C19", "=C17+C18", USD)
    hdr(w, 21, ["WACC CALCULATION", "Weight", "Cost", "Contribution"])
    label(w, "A22", "Equity")
    if wc.get("we") is not None:  # optional fixed target equity weight, so a falling share price does not lower the WACC; absent = market weights
        inp(w, "B22", wc["we"], wc["we_note"], PCT)
        put(w, "E22", "Fixed target weights; market-value equity weight today:", align=LEFT); put(w, "H22", "=C17/C19", PCT)
        w.column_dimensions["E"].width = 50
    else:
        put(w, "B22", "=C17/C19", PCT)
    put(w, "C22", "=C7", PCT); put(w, "D22", "=B22*C22", "0.00%")
    label(w, "A23", "Debt"); put(w, "B23", "=1-B22" if wc.get("we") is not None else "=C18/C19", PCT); put(w, "C23", "=C12", PCT); put(w, "D23", "=B23*C23", "0.00%")
    label(w, "A25", "WACC (before case premium)", bold=True); put(w, "C25", "=D22+D23", "0.00%", bold=True, fill=OUTF)
    for a, b2 in [(3, 7), (9, 12), (14, 19), (21, 25)]: box(w, a, b2, 1, 4)
    if tn_has_tw:
        section(w, 27, "TERMINAL WACC (MATURE STAGE — PERPETUITY DENOMINATOR)", "A", "D")
        label(w, "A28", "Terminal beta")
        if tn.get("term_beta") is not None:
            inp(w, "C28", tn["term_beta"], tn.get("term_beta_note", "ASSUMPTION: mature-stage beta in perpetuity."), "0.00")
        else:
            put(w, "C28", "=C5", "0.00")
        label(w, "A29", "Terminal equity risk premium")
        if tn.get("term_erp") is not None:
            inp(w, "C29", tn["term_erp"], tn.get("term_erp_note", "ASSUMPTION: long-run normalized ERP in perpetuity."), PCT)
        else:
            put(w, "C29", "=C6", PCT)
        label(w, "A30", "Terminal cost of equity"); put(w, "C30", "=C4+C28*C29", PCT)
        label(w, "A31", "Terminal WACC (before case premium)", bold=True); put(w, "C31", "=B22*C30+B23*C12", "0.00%", bold=True, fill=OUTF)
        box(w, 27, 31, 1, 4)
    w.column_dimensions["A"].width = 34
    for col in "BC": w.column_dimensions[col].width = 16
    w.column_dimensions["D"].width = 22 if wc.get("kd_spread") is not None else 16
    if wc.get("kd_spread") is not None and wc.get("we") is None:
        w.column_dimensions["E"].width = 16
    wb.save(path)
    return dict(px=v["px"], up=v["up"], pp=v["pp"], pe=v["pe"], tvpct=v["tvpct"], ev=v["ev"], pxf=f["pxf"], cagr=f["cagr"],
                split=f["split"], wacc=tv["wacc"], rev=rv, ebitda=ebitda, ebm=ebm, fcf=fcf, last=LASTC, s1=s1, e3=e3, fd=R["fd"], nc=R["nc"],
                trr=v["trr"], ronic=v["ronic"], rev_dcf=_rd, model_risk=_ql, rd0=RD0, q0=Q0)


def build(cfg, root=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))):
    out = os.path.join(root, cfg["folder"]); os.makedirs(out, exist_ok=True)
    cp = os.path.join(out, f"{cfg['ticker']}_Comps_{cfg['date']}.xlsx")
    dp = os.path.join(out, f"{cfg['ticker']}_DCF_Model_{cfg['date']}.xlsx")
    m1, m2, n = build_comps(cfg, cp)
    refs = build_dcf(cfg, dp, m1, m2, n)
    return cp, dp, refs
