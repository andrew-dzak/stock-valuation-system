"""Pure-Python DCF evaluator, Reverse DCF solver, and model-risk flags (the quality grade is in quality.py).

Mirrors builders/dcf_engine.py formula-for-formula so solved Reverse DCF inputs
and model-risk flags agree with LibreOffice-recalculated Excel workbooks.
"""
import datetime as dt
import hashlib
import json
import sys
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)


def _parse_date(val):
    """Parse 'YYYY,M,D' or 'YYYY-MM-DD' into datetime.date."""
    if isinstance(val, dt.date):
        return val
    s = str(val).strip()
    if "," in s:
        y, m, d = (int(x.strip()) for x in s.split(","))
        return dt.date(y, m, d)
    return dt.date.fromisoformat(s)


def _rnd(x, n=4):
    return round(x, n) if isinstance(x, (int, float)) else x


def eval_capacity(cfg, case_name):
    """Exact Python mirror of dcf_engine.build_capacity().

    Returns (rev_M_list, da_pct_list, cx_pct_list) of length N.
    """
    cap = cfg["capacity"]
    N = len(cfg["years"])
    first = int(cap["first"])
    sh = {k: float(v) for k, _, _, v, _, _ in cap["shared"]}
    term = sh["term"]
    short = sh["short"]
    dshort = sh["dshort"]
    dlong = sh["dlong"]

    q = cap["cases"][case_name]
    life = int(q["life"])
    ren = float(q["ren"])
    add = [float(x) for x in q["add"]]
    price_new = [float(x) for x in q["price"]]
    capgw = [float(x) for x in q["capgw"]]

    leg_gw = [float(x) for x in cap["leg_gw"]]
    leg_price = [float(x) for x in cap["leg_price"]]
    leg_da = [float(x) for x in cap["leg_da"]]

    inst = list(leg_gw)
    gw = []
    running = 0.0
    for g in leg_gw:
        running += g
        gw.append(running)
    price_all = list(leg_price) + price_new

    def _fac(age):
        if age == 0:
            return 0.5
        if 1 <= age < term:
            return 1.0
        if term <= age < life:
            return ren
        if age == life:
            return 0.5 * ren
        return 0.0

    def _dep(age, n):
        if age == 0 or age == n:
            return 0.5 / n
        if 1 <= age < n:
            return 1.0 / n
        return 0.0

    cx_all = []
    rev_M, da_pct, cx_pct = [], [], []
    for k in range(N):
        idx = 3 + k
        Y = first + idx
        prev_gw = gw[idx - 1]
        if k == N - 1:
            repl = prev_gw / life
        else:
            repl = sum(inst[j] for j in range(idx) if (first + j) == Y - life)
        cur_inst = add[k] + repl
        cur_gw = prev_gw + add[k]
        inst.append(cur_inst)
        gw.append(cur_gw)

        cx_k = add[k] * capgw[k] + repl * capgw[k] * short
        cx_all.append(cx_k)

        rev_k = sum(
            inst[j] * price_all[j] * _fac(Y - (first + j))
            for j in range(idx + 1)
        )
        da_k = leg_da[k] + sum(
            cx_all[j] * (short * _dep(k - j, dshort) + (1.0 - short) * _dep(k - j, dlong))
            for j in range(k + 1)
        )
        rev_M.append(rev_k * 1000.0)
        da_pct.append(da_k / rev_k if rev_k else 0.0)
        cx_pct.append(cx_k / rev_k if rev_k else 0.0)

    return rev_M, da_pct, cx_pct


def _per_share(eq_val, fd, claims):
    if not claims:
        return eq_val / fd if fd > 0 else 0.0
    best = eq_val / fd
    cum_sh = 0.0
    cum_pr = 0.0
    for _, n, k, _ in claims:
        cum_sh += float(n)
        cum_pr += float(n) * float(k)
        val = (eq_val + cum_pr) / (fd + cum_sh)
        if val < best:
            best = val
    return best


def eval_dcf(cfg, case_name="BASE", dr=0.0, dm=0.0):
    """Exact Python mirror of dcf_engine.build_dcf().

    dr: additive revenue growth shift (pp/yr) when rev_mode=='growth',
        or multiplicative revenue shift (*(1+dr)) when rev_mode=='abs'.
    dm: additive gross margin shift (pp) applied to every projection year.
    """
    import cfg_common

    rf = float(cfg.get("rf", cfg_common.RF_USD))
    erp = float(cfg.get("erp", cfg_common.ERP))
    N = len(cfg["years"])
    rev_abs = cfg["rev_mode"] == "abs"
    opex_abs = cfg["opex_mode"] == "abs"
    cap_abs = cfg["capex_mode"] == "abs"

    px_cur = float(cfg["price"])
    fd = float(cfg["shares"]) + sum(float(v) for _, v, _ in cfg.get("dilution", []))
    nc = sum(float(v) for _, v, _, is_debt in cfg["bridge"] if not is_debt) - sum(
        float(v) for _, v, _, is_debt in cfg["bridge"] if is_debt
    )
    debt = sum(float(v) for _, v, _, is_debt in cfg["bridge"] if is_debt)
    wd_cfg = cfg.get("winddown")
    floor = max(0.0, nc + sum(float(v) for _, v, _ in wd_cfg)) if wd_cfg else 0.0

    hc_cfg = cfg.get("case_haircut") or {}
    hc = float(hc_cfg[case_name][0]) if case_name in hc_cfg else 0.0
    claims = cfg.get("claims") or []

    v = cfg["cases"][case_name]["v"]
    v_rev, v_gm = v[0], [float(x) for x in v[1]]
    v_opex = [[float(x) for x in v[2 + i]] for i in range(4)]
    v_da, v_cx = v[6], v[7]
    v_nwc = [float(x) for x in v[8]]
    tax_rate = float(v[9])
    case_prem = float(v[10])
    g = float(v[11])
    exit_m = float(v[12])

    if v_rev == "capacity":
        cap_rev, cap_da, cap_cx = eval_capacity(cfg, case_name)
        rev_vals = cap_rev
        da_vals = cap_da
        cx_vals = cap_cx
    else:
        rev_vals = [float(x) for x in v_rev]
        da_vals = [float(x) for x in v_da]
        cx_vals = [float(x) for x in v_cx]

    # WACC
    wc = cfg["wacc"]
    beta = float(wc["beta"])
    ke = rf + beta * erp
    if wc.get("kd_spread") is not None:
        kd = rf + float(wc["kd_spread"])
    else:
        kd = float(wc["kd"])
    kd_at = kd * (1.0 - tax_rate)
    if wc.get("we") is not None:
        we = float(wc["we"])
    else:
        eq_mv = px_cur * fd
        denom = eq_mv + debt
        we = (eq_mv / denom) if denom > 0 else 1.0
    wacc = we * ke + (1.0 - we) * kd_at + case_prem

    # Term norm
    tn_raw = cfg.get("term_norm")
    tn = (dict(tn_raw) if isinstance(tn_raw, dict) else {}) if tn_raw else None
    has_tn = tn is not None
    tn_mode = tn.get("mode", "capex") if has_tn else None
    tn_norm_nwc = tn.get("norm_nwc", True) if has_tn else False
    tn_has_tw = bool(has_tn and (tn.get("term_erp") is not None or tn.get("term_beta") is not None))
    if tn_has_tw:
        t_beta = float(tn["term_beta"]) if tn.get("term_beta") is not None else beta
        t_erp = float(tn["term_erp"]) if tn.get("term_erp") is not None else erp
        t_ke = rf + t_beta * t_erp
        twacc = we * t_ke + (1.0 - we) * kd_at + case_prem
    else:
        twacc = wacc

    # Dates & discounting
    vd = _parse_date(cfg["date"])
    base_fye = _parse_date(cfg["base_fye"])
    stub = (base_fye - vd).days / 365.0
    bs_raw = cfg.get("bs_date")
    if bs_raw:
        bs_dt = _parse_date(bs_raw)
        next_fye = base_fye + dt.timedelta(days=365)
        if bs_dt > base_fye:
            y1_wt = max(0.0, min(1.0, (next_fye - bs_dt).days / 365.0))
            mid_ord = (bs_dt.toordinal() + next_fye.toordinal()) / 2.0
            per0 = max(0.0, (mid_ord - vd.toordinal()) / 365.0)
        else:
            y1_wt = 1.0
            per0 = max(0.0, stub + 0.5)
    else:
        y1_wt = 1.0
        per0 = max(0.0, stub + 0.5)

    # NOL
    nol_cfg = cfg.get("nol_start")
    has_nol = nol_cfg is not None
    nol_cap = float(cfg.get("nol_cap", 0.80))
    if has_nol:
        nol_op = float(nol_cfg[0] if isinstance(nol_cfg, (tuple, list)) else nol_cfg)
    else:
        nol_op = 0.0

    # Projections
    base_rev = float(cfg["base"]["rev"])
    prev_rev = base_rev
    revs, ebitdas, ebits, fcfs = [], [], [], []
    spv = 0.0
    last_nopat = 0.0
    last_da = 0.0
    last_cx = 0.0
    last_nwc = 0.0
    last_nwc_pct = 0.0

    for k in range(N):
        if rev_abs:
            rt = rev_vals[k] * (1.0 + dr)
        else:
            rt = prev_rev * (1.0 + rev_vals[k] + dr)
        gp = rt * (v_gm[k] + dm)
        ox = sum(v_opex[i][k] for i in range(4))
        opex = ox if opex_abs else rt * ox
        ebitda = gp - opex
        da = da_vals[k] if cap_abs else rt * da_vals[k]
        ebit = ebitda - da
        if has_nol:
            nol_u = min(nol_cap * max(0.0, ebit), nol_op)
            nol_cl = nol_op - nol_u + max(0.0, -ebit)
            tax = max(0.0, (ebit - nol_u) * tax_rate)
            nol_op = nol_cl
        else:
            tax = max(0.0, ebit * tax_rate)
        nopat = ebit - tax
        cx = cx_vals[k] if cap_abs else rt * cx_vals[k]
        nwc = (rt - prev_rev) * v_nwc[k]
        fcf = nopat + da - cx - nwc

        per_k = per0 if k == 0 else max(0.0, stub + 0.5 + k)
        wt_k = y1_wt if k == 0 else 1.0
        dfr = 1.0 / ((1.0 + wacc) ** per_k) if (1.0 + wacc) > 0 else 0.0
        spv += fcf * wt_k * dfr

        revs.append(rt)
        ebitdas.append(ebitda)
        ebits.append(ebit)
        fcfs.append(fcf)

        prev_rev = rt
        last_nopat = nopat
        last_da = da
        last_cx = cx
        last_nwc = nwc
        last_nwc_pct = v_nwc[k]

    last_rev = revs[-1]
    last_ebitda = ebitdas[-1]
    last_fcf = fcfs[-1]

    # Terminal value
    if has_tn:
        if tn_mode == "capex":
            tda, tcx = last_cx, last_cx
        elif tn_mode == "da":
            tda, tcx = last_da, last_da
        elif tn_mode == "mid":
            tda = tcx = 0.5 * (last_da + last_cx)
        elif tn_mode == "explicit" or ("da_pct" in tn and "cx_pct" in tn):
            tda = last_rev * float(tn["da_pct"])
            tcx = last_rev * float(tn["cx_pct"])
        else:
            raise ValueError(f"unknown term_norm mode {tn_mode!r}")
        t_ebit = last_ebitda - tda
        tnopat = t_ebit - max(0.0, t_ebit * tax_rate)
        if tn_norm_nwc:
            tfcf = (tnopat + tda - tcx) * (1.0 + g) - last_rev * g * last_nwc_pct
        else:
            tfcf = (tnopat + tda - tcx - last_nwc) * (1.0 + g)
        tvp = tfcf / (twacc - g) if (twacc - g) > 1e-6 else 0.0
        trr = (1.0 - tfcf / (tnopat * (1.0 + g))) if (tnopat > 0 and (1.0 + g) > 0) else None
    else:
        tfcf = last_fcf * (1.0 + g)
        tvp = tfcf / (wacc - g) if (wacc - g) > 1e-6 else 0.0
        trr = (1.0 - last_fcf / last_nopat) if last_nopat > 0 else None

    ronic = (g / trr) if (trr is not None and trr > 0 and g > 0) else None
    tve = max(0.0, last_ebitda) * exit_m
    tvb = 0.5 * tve + 0.5 * tvp
    tvdf = 1.0 / ((1.0 + wacc) ** (stub + N)) if (1.0 + wacc) > 0 else 0.0
    pvtv = tvb * tvdf
    ev = spv + pvtv
    tvpct = (pvtv / ev) if ev != 0 else None

    eq = max(floor, (ev + nc) * (1.0 - hc))
    eq_pp = max(floor, (spv + tvp * tvdf + nc) * (1.0 - hc))
    eq_pe = max(floor, (spv + tve * tvdf + nc) * (1.0 - hc))

    px = _per_share(eq, fd, claims)
    pp = _per_share(eq_pp, fd, claims)
    pe = _per_share(eq_pe, fd, claims)

    base_cagr = (
        (last_rev / base_rev) ** (1.0 / N) - 1.0
        if (base_rev > 0 and last_rev > 0)
        else None
    )

    return dict(
        px=px, pp=pp, pe=pe, ev=ev, spv=spv, pvtv=pvtv, tvpct=tvpct,
        nc=nc, debt=debt, fd=fd, wacc=wacc, twacc=twacc, kd=kd,
        revs=revs, ebitdas=ebitdas, ebits=ebits, fcfs=fcfs,
        base_cagr=base_cagr, trr=trr, ronic=ronic,
    )


def _bisect(fn, lo, hi, target, iters=60):
    flo = fn(lo) - target
    fhi = fn(hi) - target
    if abs(flo) < 1e-9:
        return lo
    if abs(fhi) < 1e-9:
        return hi
    if flo * fhi > 0:
        return None
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        fm = fn(mid) - target
        if abs(fm) < 1e-9:
            return mid
        if flo * fm <= 0:
            hi = mid
            fhi = fm
        else:
            lo = mid
            flo = fm
    return 0.5 * (lo + hi)


def solve_reverse_dcf(cfg, case_name="BASE"):
    """Solve for the revenue growth/scale and EBIT margin shift implied by cfg['price']."""
    target_px = float(cfg["price"])
    N = len(cfg["years"])
    rev_abs = cfg["rev_mode"] == "abs"
    base_rev = float(cfg["base"]["rev"])
    base_res = eval_dcf(cfg, case_name, dr=0.0, dm=0.0)
    base_cagr = base_res["base_cagr"]

    if rev_abs:
        grid_lo, grid_hi, n_pts = -0.95, 8.0, 50
    else:
        grid_lo, grid_hi, n_pts = -0.45, 1.20, 41

    grid = [grid_lo + (grid_hi - grid_lo) * i / (n_pts - 1) for i in range(n_pts)]
    fn_dr = lambda d: eval_dcf(cfg, case_name, dr=d, dm=0.0)["px"]
    vals = [fn_dr(x) for x in grid]

    bracket = None
    for i in range(len(grid) - 1):
        v0, v1 = vals[i] - target_px, vals[i + 1] - target_px
        if v0 == 0:
            bracket = (grid[i], grid[i])
            break
        if v0 * v1 <= 0:
            bracket = (grid[i], grid[i + 1])
            break

    implied_dr = None
    implied_cagr = None
    cagr_gap = None
    implied_rev_scale = None
    verify_px = None

    if bracket is not None:
        implied_dr = bracket[0] if bracket[0] == bracket[1] else _bisect(fn_dr, bracket[0], bracket[1], target_px)
        sol_res = eval_dcf(cfg, case_name, dr=implied_dr, dm=0.0)
        verify_px = sol_res["px"]
        if rev_abs:
            implied_rev_scale = 1.0 + implied_dr
        if base_rev > 0 and sol_res["revs"][-1] > 0:
            implied_cagr = (sol_res["revs"][-1] / base_rev) ** (1.0 / N) - 1.0
            if base_cagr is not None:
                cagr_gap = implied_cagr - base_cagr
            status = "ok"
        else:
            status = "ok_scale" if rev_abs else "ok"
    else:
        if target_px <= min(vals):
            status = "at_floor"
        elif target_px > max(vals):
            status = "above_range"
        else:
            status = "unsolved"

    # Implied EBIT margin shift (holding Base revenue fixed)
    m_lo, m_hi, m_pts = -0.40, 0.40, 41
    m_grid = [m_lo + (m_hi - m_lo) * i / (m_pts - 1) for i in range(m_pts)]
    fn_dm = lambda m: eval_dcf(cfg, case_name, dr=0.0, dm=m)["px"]
    m_vals = [fn_dm(x) for x in m_grid]
    m_bracket = None
    for i in range(len(m_grid) - 1):
        v0, v1 = m_vals[i] - target_px, m_vals[i + 1] - target_px
        if v0 == 0:
            m_bracket = (m_grid[i], m_grid[i])
            break
        if v0 * v1 <= 0:
            m_bracket = (m_grid[i], m_grid[i + 1])
            break
    implied_dm = None
    if m_bracket is not None:
        implied_dm = m_bracket[0] if m_bracket[0] == m_bracket[1] else _bisect(fn_dm, m_bracket[0], m_bracket[1], target_px)

    return dict(
        status=status,
        mode="abs" if rev_abs else "growth",
        base_cagr=_rnd(base_cagr, 4),
        implied_cagr=_rnd(implied_cagr, 4),
        cagr_gap=_rnd(cagr_gap, 4),
        implied_dr=_rnd(implied_dr, 4),
        implied_rev_scale=_rnd(implied_rev_scale, 4),
        implied_margin_shift=_rnd(implied_dm, 4),
        verify_px=_rnd(verify_px, 4),
    )


def compute_model_risk(cfg):
    """Warnings about the model itself, from its own Base and Bear forecasts. Not a grade of the company."""
    base = eval_dcf(cfg, "BASE")
    bear = eval_dcf(cfg, "BEAR")
    price = float(cfg["price"])

    nc = base["nc"]
    debt = base["debt"]
    kd = base["kd"]
    y1_ebitda = base["ebitdas"][0]
    y1_ebit = base["ebits"][0]
    ebitda3 = sum(base["ebitdas"][:3])
    fcf3 = sum(base["fcfs"][:3])
    fcf2 = sum(base["fcfs"][:2])
    ev = base["ev"]
    pvtv = base["pvtv"]
    base_px = base["px"]

    net_debt_ebitda = (-nc / y1_ebitda) if y1_ebitda > 0 else None
    no_debt = debt <= 0
    interest_coverage = (y1_ebit / (debt * kd)) if (debt > 0 and kd > 0) else None
    fcf_conv = (fcf3 / ebitda3) if ebitda3 > 0 else None
    tv_pct = (pvtv / ev) if ev > 0 else None
    tv_method_split = (abs(base["pp"] - base["pe"]) / base_px) if base_px > 0 else None
    bear_downside = (bear["px"] / price - 1.0) if price > 0 else None
    base_cagr = base["base_cagr"]

    severe_flags = []
    warn_flags = []

    if (-nc) > 0 and y1_ebitda <= 0:
        severe_flags.append("Unprofitable + net debt")
    if debt > 0 and y1_ebit <= 0:
        severe_flags.append("Neg EBIT w/ debt")
    if debt > 0 and interest_coverage is not None and interest_coverage < 3.0:
        severe_flags.append(f"Low interest cov ({interest_coverage:.1f}x)")

    if net_debt_ebitda is not None and net_debt_ebitda > 3.5:
        warn_flags.append(f"High leverage ({net_debt_ebitda:.1f}x)")
    if (fcf_conv is not None and fcf_conv < 0.35) or fcf2 < 0:
        warn_flags.append("Weak/neg FCF conv")
    if tv_pct is not None and tv_pct > 0.80:
        warn_flags.append(f"High TV weight ({tv_pct * 100:.0f}%)")
    if tv_method_split is not None and tv_method_split > 0.35:
        warn_flags.append(f"Perp/Exit split ({tv_method_split * 100:.0f}%)")
    if base_cagr is not None and base_cagr < 0.0:
        warn_flags.append("Shrinking Base rev")
    if bear_downside is not None and bear_downside < -0.50:
        warn_flags.append(f"Severe Bear ({bear_downside * 100:.0f}%)")

    flags = severe_flags + warn_flags
    return dict(
        flags=flags,
        no_debt=no_debt,
        net_debt_ebitda=_rnd(net_debt_ebitda, 2),
        interest_coverage=_rnd(interest_coverage, 2),
        fcf_conv=_rnd(fcf_conv, 3),
        tv_pct=_rnd(tv_pct, 3),
        tv_method_split=_rnd(tv_method_split, 3),
        bear_downside=_rnd(bear_downside, 3),
        base_cagr=_rnd(base_cagr, 4),
    )


MARGIN_SWING = 0.02   # 2 points of margin, applied to every forecast year
FRAGILE_SWING = 0.20  # Base moves this much or more: shown as fragile


def margin_swing(cfg):
    """How far the Base value moves when margins are 2 points lower / higher, as fractions of Base. A warning only.

    None when Base is zero or the value rests on a wind-down floor, where a percentage would mislead.
    """
    base = eval_dcf(cfg)["px"]
    if base <= 0:
        return None
    low, high = (round(eval_dcf(cfg, dm=d)["px"] / base - 1.0, 3) for d in (-MARGIN_SWING, MARGIN_SWING))
    if low == high == 0:
        return None
    return dict(low=low, high=high, fragile=round(max(abs(low), abs(high)), 2) >= FRAGILE_SWING)


def method_id(cfg):
    """Fingerprint of structural valuation METHOD, not of company-specific thesis inputs.

    momentum.py uses it to leave out Base changes that come from editing the model structure.
    Forecasts, beta, kd/kd_spread, terminal growth, exit multiple, cash, shares, price and the
    market risk-free rate are excluded so real fundamental de-ratings are not masked.
    """
    import cfg_common

    w = cfg["wacc"]
    key = [cfg.get("erp", cfg_common.ERP), w.get("we"),
           cfg.get("term_norm"), {k: v[0] for k, v in (cfg.get("case_haircut") or {}).items()},
           [cfg["cases"][c]["v"][10] for c in ("BEAR", "BASE", "BULL")], len(cfg["years"]), "capacity" in cfg]
    return hashlib.sha256(json.dumps(key, sort_keys=True, default=str).encode()).hexdigest()[:12]


def analyze_cfg(cfg):
    """Return JSON-serializable Reverse DCF and model-risk diagnostics (sync_diagnostics.py adds the quality grade)."""
    return {
        "reverse_dcf": solve_reverse_dcf(cfg, "BASE"),
        "model_risk": compute_model_risk(cfg),
        "margin_swing": margin_swing(cfg),
        "method": method_id(cfg),
    }
