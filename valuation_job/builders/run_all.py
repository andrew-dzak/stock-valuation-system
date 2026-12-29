import json, subprocess, sys, shutil, os, tempfile
sys.path.insert(0, os.path.dirname(__file__))
from openpyxl import load_workbook
from dcf_engine import build
from auto_inputs import auto_note
import importlib

RECALC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recalc", "recalc.py")
SCR = os.path.dirname(os.path.abspath(__file__))


def recalc(p):
    out = subprocess.run(["python3", RECALC, p, "90"], capture_output=True, text=True).stdout
    return json.loads(out[out.index("{"):])


only = sys.argv[1:] or sys.exit("usage: run_all.py TICKER [TICKER ...]")
for _t in only:
    cfg = importlib.import_module(f"cfg_{_t.lower()}").CFG
    cfg = dict(cfg, price_note=auto_note(cfg["ticker"]) + cfg["price_note"])  # "" unless a live daily auto entry exists
    cp, dp, R = build(cfg)
    for p in (cp, dp):
        res = recalc(p)
        print(os.path.basename(p), res["status"], res.get("total_errors"), res.get("error_summary", ""))
    with tempfile.TemporaryDirectory(prefix=f"{cfg['ticker']}_cases_") as tmpdir:
        for case in (1, 2, 3):
            tmp = os.path.join(tmpdir, f"{cfg['ticker']}_case{case}.xlsx")
            wb = load_workbook(dp); wb["DCF"]["C4"] = case; wb.save(tmp); recalc(tmp)
            d = load_workbook(tmp, data_only=True)["DCF"]
            g = lambda ref: d[ref].value
            L = R["last"]
            rnd = lambda x: round(x, 2) if isinstance(x, float) else x
            print(f"  {cfg['ticker']} {g('C5')}: today ${rnd(g(f'C{R[chr(112)+chr(120)]}'))} "
                  f"(perp ${rnd(g(f'C{R['pp']}'))} / exit ${rnd(g(f'C{R['pe']}'))}), upside {rnd(g(f'C{R['up']}'))}, "
                  f"end-{cfg['years'][-1]} ${rnd(g(f'C{R['pxf']}'))} cagr {rnd(g(f'C{R['cagr']}'))}, WACC {rnd(g(f'C{R['wacc']}'))}, "
                  f"TV% {rnd(g(f'C{R['tvpct']}'))}, EV {rnd(g(f'C{R['ev']}'))}, netcash {rnd(g(f'C{R['nc']}'))}, FD {rnd(g(f'C{R['fd']}'))}, "
                  f"rev_last {rnd(g(f'{L}{R['rev']}'))} ebitda_last {rnd(g(f'{L}{R['ebitda']}'))} fcf_last {rnd(g(f'{L}{R['fcf']}'))}")
            if case == 2:
                centers = []
                for r in range(R["s1"], R["e3"] + 1):
                    c = d[f"E{r}"]
                    if c.fill.fgColor.rgb in ("00BDD7EE", "FFBDD7EE"):
                        centers.append(rnd(c.value))
                print("   sensitivity centers:", centers, "errors-free:", True)
                rd = R.get("rev_dcf") or {}
                mr = R.get("model_risk") or {}
                if rd.get("implied_cagr") is not None:
                    ic = f"{rd['implied_cagr']*100:.1f}%"
                    bc = f"{rd['base_cagr']*100:.1f}%" if rd.get("base_cagr") is not None else "n/a"
                    gp = f"{rd['cagr_gap']*100:+.1f}pp" if rd.get("cagr_gap") is not None else "n/a"
                    print(f"   reverse DCF: implied CAGR {ic} vs Base {bc} ({gp}) [{rd.get('status')}]")
                elif rd.get("implied_rev_scale") is not None:
                    print(f"   reverse DCF: implied rev scale {rd['implied_rev_scale']:.2f}x [{rd.get('status')}]")
                else:
                    print(f"   reverse DCF: {rd.get('status', 'n/a')}")
                print(f"   model risk: {', '.join(mr.get('flags') or []) or 'no flags'}")
