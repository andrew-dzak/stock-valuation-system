"""Unit tests for the 2026-12-25 dcf_engine.py upgrades (backward-compat + 5 opt-in features)."""
import copy
import json
import os
import subprocess
import sys

import pytest
from openpyxl import load_workbook

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(VJ, "builders"))
from cfg_common import case  # noqa: E402
from dcf_engine import build  # noqa: E402

RECALC = os.path.join(VJ, "builders", "recalc", "recalc.py")


def _recalc(path):
    res = subprocess.run(["python3", RECALC, path, "90"], capture_output=True, text=True)
    out = res.stdout
    return json.loads(out[out.index("{"):])


def _base_cfg():
    return dict(
        name="Test Corp",
        short="Test",
        ticker="TST",
        folder="tst",
        date="2026-12-25",
        fye="Dec 31",
        base_label="FY2026E",
        base_fye="2026,12,31",
        years=["FY2027E", "FY2028E", "FY2029E", "FY2030E", "FY2031E"],
        rev_mode="growth",
        opex_mode="pct",
        capex_mode="pct",
        price=50.0,
        price_note="Test price.",
        shares=100.0,
        shares_note="Test shares.",
        dilution=[],
        bridge=[
            ("Cash", 500.0, "Test cash.", False),
            ("Debt", 1000.0, "Test debt.", True),
        ],
        base=dict(rev=1000.0, rev_note="Base rev.", gm=0.60, gm_note="Base gm."),
        wacc=dict(beta=1.20, beta_note="Test beta.", kd=0.06, kd_note="Test kd."),
        cases={
            "BEAR": case(
                [[0.05] * 5, [0.55] * 5, [0.15] * 5, [0.10] * 5, [0.05] * 5, [0.0] * 5,
                 [0.06] * 5, [0.03] * 5, [0.10] * 5, 0.21, 0.01, 0.02, 8.0],
                ["why"] * 13,
            ),
            "BASE": case(
                [[0.12, 0.10, 0.08, 0.06, 0.06], [0.60] * 5, [0.14] * 5, [0.10] * 5, [0.04] * 5, [0.0] * 5,
                 [0.06] * 5, [0.03] * 5, [0.10] * 5, 0.21, 0.0, 0.03, 12.0],
                ["why"] * 13,
            ),
            "BULL": case(
                [[0.15] * 5, [0.65] * 5, [0.12] * 5, [0.09] * 5, [0.04] * 5, [0.0] * 5,
                 [0.06] * 5, [0.03] * 5, [0.10] * 5, 0.21, -0.005, 0.035, 16.0],
                ["why"] * 13,
            ),
        },
        peers=[
            dict(name="Peer A", tk="PA", rev=2000, gm=0.55, ebitda=500, mcap=5000, ev=5200, ni=300,
                 src="test-source", px_date="2026-12-24"),
        ],
        target_ltm=dict(rev=1000, gm=0.60, ebitda=300, mcap=5000, ev=5500, ni=200, src="test-source"),
        comps_title="TEST COMPS",
        comps_notes=["Test note."],
    )


def _build_and_check(tmp_path, cfg):
    cp, dp, refs = build(cfg, root=str(tmp_path))
    for p in (cp, dp):
        r = _recalc(p)
        assert r["status"] == "success" and r.get("total_errors", 0) == 0, f"{p}: {r}"
    wb_d = load_workbook(dp, data_only=True)
    d = wb_d["DCF"]
    base_px = d[f"C{refs['px']}"].value
    centers = []
    for rr in range(refs["s1"], refs["e3"] + 1):
        c = d[f"E{rr}"]
        if c.fill.fgColor.rgb in ("00BDD7EE", "FFBDD7EE"):
            centers.append(c.value)
    assert len(centers) == 3, f"expected 3 sensitivity centers, got {centers}"
    for c in centers:
        assert abs(c - base_px) < 0.015, f"center {c} != base {base_px}"
    return cp, dp, refs, wb_d, load_workbook(dp, data_only=False)


def test_legacy_config_and_dynamic_comps_date(tmp_path):
    cfg = _base_cfg()
    cp, dp, refs, wb_d, _ = _build_and_check(tmp_path, cfg)
    comps_txt = "\n".join(str(c.value or "") for row in load_workbook(cp)["Comps"].iter_rows() for c in row)
    assert "2026-12-24" in comps_txt
    assert "2026-10-19" not in comps_txt
    assert wb_d["DCF"][f"C{refs['px']}"].value > 0


def test_kd_spread_updates_wacc_and_sens3(tmp_path):
    cfg = _base_cfg()
    cfg["wacc"] = dict(beta=1.20, beta_note="Test.", kd_spread=0.015, kd_note="BBB spread.")
    cfg["rf"] = 0.05
    _, dp, refs, wb_d, wb_f = _build_and_check(tmp_path, cfg)
    assert wb_f["WACC"]["C10"].value == "=C4+E10"
    assert abs(wb_d["WACC"]["C10"].value - 0.065) < 1e-6
    # Sens 3 formulas must reference WACC!$E$10 so kd moves with rf
    sens3_formula = wb_f["DCF"][f"C{refs['e3']}"].value
    assert "WACC!$E$10" in sens3_formula


def test_bs_date_prorates_year1_and_clamps_period(tmp_path):
    cfg_no_bs = _base_cfg()
    cfg_no_bs["base_fye"] = "2026,7,31"
    _, _, refs0, wb0, wb0_f = _build_and_check(tmp_path, cfg_no_bs)
    assert wb0_f["DCF"][f"F{refs0['fcf'] + 5}"].value.startswith("=MAX(0,")

    cfg = _base_cfg()
    cfg["base_fye"] = "2026,7,31"
    cfg["bs_date"] = "2026,10,31"
    cfg["bs_date_note"] = "Q1 FY27 balance sheet."
    _, _, refs, wb_d, wb_f = _build_and_check(tmp_path, cfg)
    d = wb_d["DCF"]
    # Year-1 weight should be ~0.75 (273/365)
    wt = [d.cell(r, 3).value for r in range(1, 40) if "remaining FCF weight" in str(d.cell(r, 1).value)][0]
    assert 0.70 < wt < 0.80, f"unexpected y1_wt={wt}"
    assert d[f"C{refs['px']}"].value < wb0["DCF"][f"C{refs0['px']}"].value
    # Price outlook: cumulative FCF must use the same Year-1 weight (cash before bs_date is already in net cash)
    fcfs = [d.cell(refs["fcf"], k).value for k in range(6, 11)]
    cum = [d.cell(r, 3).value for r in range(1, d.max_row + 1) if "Cumulative unlevered FCF" in str(d.cell(r, 1).value)][0]
    assert abs(cum - (fcfs[0] * wt + sum(fcfs[1:]))) < 0.01
    # Year 1 discount period must be >= 0
    assert d[f"F{refs['fcf'] + 5}"].value >= 0


def test_nol_start_shields_tax_and_decrements(tmp_path):
    cfg0 = _base_cfg()
    _, _, refs0, wb0, _ = _build_and_check(tmp_path, cfg0)

    cfg = _base_cfg()
    cfg["nol_start"] = (400.0, "Opening federal NOL.")
    _, _, refs, wb_d, _ = _build_and_check(tmp_path, cfg)
    d = wb_d["DCF"]
    assert d[f"C{refs['px']}"].value > wb0["DCF"][f"C{refs0['px']}"].value
    # Find NOL utilized row and verify <= 80% of EBIT
    ebit_row = refs["ebitda"] + 3
    nol_u_row = ebit_row + 3
    ebit_y1 = d[f"F{ebit_row}"].value
    nol_u_y1 = d[f"F{nol_u_row}"].value
    assert abs(nol_u_y1 - min(0.80 * max(0.0, ebit_y1), 400.0)) < 0.01


def test_term_norm_normalizes_reinvestment_and_twacc(tmp_path):
    cfg0 = _base_cfg()
    _, _, refs0, wb0, _ = _build_and_check(tmp_path, cfg0)
    pp0 = wb0["DCF"][f"C{refs0['pp']}"].value

    cfg = _base_cfg()
    cfg["term_norm"] = dict(mode="capex", norm_nwc=True, term_erp=0.055, term_beta=1.05)
    cfg["erp"] = 0.065
    _, _, refs, wb_d, wb_f = _build_and_check(tmp_path, cfg)
    # Terminal WACC rows exist below row 25, while row 25 WACC stays intact
    assert wb_f["WACC"]["C25"].value == "=D22+D23"
    assert wb_f["WACC"]["C31"].value == "=B22*C30+B23*C12"
    assert wb_d["WACC"]["C31"].value < wb_d["WACC"]["C25"].value
    assert wb_d["DCF"][f"C{refs['pp']}"].value > pp0


def test_scalar_claims_formula_and_math(tmp_path):
    cfg = _base_cfg()
    cfg["claims"] = [
        ("Convert A", 20.0, 20.0, "Strike $20."),
        ("Warrant B", 10.0, 100.0, "Strike $100."),
    ]
    _, _, refs, wb_d, wb_f = _build_and_check(tmp_path, cfg)
    px_f = wb_f["DCF"][f"C{refs['px']}"].value
    assert "SUMPRODUCT(MIN(" not in px_f
    assert px_f.startswith("=MIN(")
    eq = wb_d["DCF"][f"C{refs['ev']}"].value + wb_d["DCF"][f"C{refs['nc']}"].value
    # Exact TSM check: try exercising 0, 1, or 2 tranches and pick minimum
    candidates = [
        eq / 100.0,
        (eq + 20.0 * 20.0) / 120.0,
        (eq + 20.0 * 20.0 + 10.0 * 100.0) / 130.0,
    ]
    expected = min(candidates)
    assert abs(wb_d["DCF"][f"C{refs['px']}"].value - expected) < 0.01


def test_stub_below_minus_half_does_not_shift_later_periods(tmp_path):
    """Bug 1: without bs_date, Year 2..N must be MAX(0, STUB+0.5+k), not chained off clamped Year 1."""
    cfg = _base_cfg()
    cfg["date"] = "2026-12-25"
    cfg["base_fye"] = "2026,4,1"  # stub = -268/365 = -0.734 yrs -> stub+0.5 = -0.234
    _, _, refs, wb_d, _ = _build_and_check(tmp_path, cfg)
    d = wb_d["DCF"]
    per_row = refs["fcf"] + 5
    periods = [d.cell(per_row, col).value for col in range(6, 11)]
    stub = -268 / 365.0
    assert abs(periods[0] - 0.0) < 1e-6
    for k in range(1, 5):
        expected = max(0.0, stub + 0.5 + k)
        assert abs(periods[k] - expected) < 1e-3, f"year {k+1}: {periods[k]} != {expected}"


def test_sens2_nol_dynamic_carryforward(tmp_path):
    """Bug 2: Sens2_NOL recalculates NOL carryforward dynamically across shifted margin/revenue cells."""
    cfg = _base_cfg()
    cfg["nol_start"] = (500.0, "Opening NOL.")
    # Make Year 1 low/negative EBIT when margin drops by -5pp in Sensitivity 2
    cfg["cases"]["BASE"] = case(
        [[0.05] * 5, [0.30] * 5, [0.15] * 5, [0.10] * 5, [0.05] * 5, [0.0] * 5,
         [0.06] * 5, [0.03] * 5, [0.05] * 5, 0.25, 0.0, 0.03, 12.0],
        ["why"] * 13,
    )
    _, dp, refs, wb_d, wb_f = _build_and_check(tmp_path, cfg)
    assert "Sens2_NOL" in wb_f.sheetnames
    sn = wb_d["Sens2_NOL"]
    d = wb_d["DCF"]
    # Check cell (i=2, j=0) -> dr=0, dm=-5pp (row 0 EBIT is negative, adds to closing NOL)
    b0 = 3 + (2 * 5 + 0) * 8
    y1_ebit = sn.cell(b0 + 2, 6).value
    y1_open = sn.cell(b0 + 3, 6).value
    y1_used = sn.cell(b0 + 4, 6).value
    y1_close = sn.cell(b0 + 5, 6).value
    assert abs(y1_open - 500.0) < 0.01
    assert abs(y1_used - min(0.80 * max(0.0, y1_ebit), y1_open)) < 0.01
    assert abs(y1_close - (y1_open - y1_used + max(0.0, -y1_ebit))) < 0.01
    # Closing NOL flows into Year 2 Opening NOL
    assert abs(sn.cell(b0 + 3, 7).value - y1_close) < 0.01
    # Verify DCF Sens2 links to Sens2_NOL
    s2_hdr_row = None
    for rr in range(refs["s1"], refs["e3"]):
        if "SENSITIVITY 2" in str(d.cell(rr, 1).value or ""):
            s2_hdr_row = rr
            break
    assert wb_f["DCF"].cell(s2_hdr_row + 5, 3).value.startswith("=Sens2_NOL!")


def test_term_norm_norm_nwc_false_anchors_nwc_in_t1(tmp_path):
    """Bug 3: t1() anchors LASTC$nwc when term_norm has norm_nwc=False."""
    cfg = _base_cfg()
    cfg["term_norm"] = dict(mode="capex", norm_nwc=False)
    _, _, refs, _, wb_f = _build_and_check(tmp_path, cfg)
    d = wb_f["DCF"]
    cell_f = d.cell(refs["s1"] + 3, 3).value
    assert "$J$" in cell_f
    # Ensure no unanchored $J followed by digit without $
    import re
    assert not re.search(r"\$J\d+", cell_f), f"unanchored ref in t1: {cell_f}"


def test_trr_and_ronic_diagnostics(tmp_path):
    """Implied terminal RONIC and reinvestment rate rows compute accurately or NM."""
    cfg = _base_cfg()
    cfg["term_norm"] = dict(mode="capex", norm_nwc=True)
    _, _, refs, wb_d, _ = _build_and_check(tmp_path, cfg)
    d = wb_d["DCF"]
    trr = d[f"C{refs['trr']}"].value
    ronic = d[f"C{refs['ronic']}"].value
    assert isinstance(trr, (int, float)) and trr > 0
    assert isinstance(ronic, (int, float)) and abs(ronic - 0.03 / trr) < 1e-4

    # When D&A >> CapEx without term_norm, FCF > NOPAT -> trr < 0 -> RONIC = "NM"
    cfg_nm = _base_cfg()
    cfg_nm["cases"]["BASE"] = case(
        [[0.12, 0.10, 0.08, 0.06, 0.06], [0.60] * 5, [0.14] * 5, [0.10] * 5, [0.04] * 5, [0.0] * 5,
         [0.10] * 5, [0.01] * 5, [0.0] * 5, 0.21, 0.0, 0.03, 12.0],
        ["why"] * 13,
    )
    _, _, refs2, wb2, _ = _build_and_check(tmp_path, cfg_nm)
    assert wb2["DCF"][f"C{refs2['trr']}"].value < 0
    assert wb2["DCF"][f"C{refs2['ronic']}"].value == "NM"


def test_native_currency_units(tmp_path):
    """Native currency/unit keys replace USD labels and formats cleanly."""
    cfg = _base_cfg()
    cfg.update(
        currency_sym="¥", money_unit="¥bn", share_unit="bn shares",
        ps_fmt='¥#,##0;(¥#,##0);"-"', sh_fmt="0.00000", split_ps_fmt="¥#,##0",
        rf_label="Risk-free rate (10Y JGB)", subtitle_units="¥ in billions except per-share (¥)",
    )
    _, _, refs, _, wb_f = _build_and_check(tmp_path, cfg)
    d = wb_f["DCF"]
    w = wb_f["WACC"]
    assert "¥ in billions" in d["A2"].value
    assert "(¥bn)" in d[f"A{refs['ev']}"].value
    assert "(bn shares)" in d[f"A{refs['fd']}"].value
    assert d[f"C{refs['px']}"].number_format == '¥#,##0;(¥#,##0);"-"'
    assert "¥#,##0" in d[f"C{refs['split']}"].value
    assert w["A4"].value == "Risk-free rate (10Y JGB)"
