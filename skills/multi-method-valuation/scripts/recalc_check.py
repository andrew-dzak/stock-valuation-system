#!/usr/bin/env python3
"""Recalculate a workbook with headless LibreOffice and report formula errors plus key outputs.

Usage:  python3 recalc_check.py model.xlsx [timeout_seconds]

The original file is left untouched (LibreOffice can drop comments/chart styling on re-save);
a recalculated copy is written to a temp folder and read back with openpyxl.
Prints JSON: status, total_formulas, total_errors, error locations, the football-field table,
and whether each sensitivity-table centre cell equals its base-case value.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from openpyxl import load_workbook

ERRS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#NULL!", "#NUM!", "#N/A", "Err:")


def main():
    src = os.path.abspath(sys.argv[1])
    timeout = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise SystemExit("LibreOffice (soffice) not found - install it to recalculate, or open the file in Excel")
    tmp = tempfile.mkdtemp()
    profile = tempfile.mkdtemp()
    subprocess.run([soffice, f"-env:UserInstallation=file://{profile}", "--headless", "--calc", "--convert-to", "xlsx",
                    "--outdir", tmp, src], capture_output=True, timeout=timeout)
    out = os.path.join(tmp, os.path.basename(src))
    if not os.path.exists(out):
        raise SystemExit("LibreOffice conversion failed")
    wf, wv = load_workbook(src), load_workbook(out, data_only=True)
    nform, errors = 0, {}
    for ws in wf.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    nform += 1
                    v = wv[ws.title][c.coordinate].value
                    if isinstance(v, str) and v.startswith(ERRS):  # blank results (e.g. IF(...,"")) are fine
                        errors.setdefault(str(v), []).append(f"{ws.title}!{c.coordinate}")
    # football field table
    ff = wv["Football Field"]
    table = []
    for r in range(6, ff.max_row + 1):
        name = ff[f"A{r}"].value
        if not name:
            break
        table.append({"method": name, **{k: ff[f"{col}{r}"].value for k, col in zip(("bear", "base", "bull", "weight"), "BCDE")}})
    checks = []
    meta_path = sys.argv[3] if len(sys.argv) > 3 else None
    if meta_path and os.path.exists(meta_path):
        meta = json.load(open(meta_path))
        for name, centre, base in meta.get("sensitivity_centers", []):
            s1, c1 = centre.split("!"); s2, c2 = base.split("!")
            a, b = wv[s1][c1].value, wv[s2][c2].value
            checks.append({"table": name, "centre": a, "base": b, "match": a is not None and b is not None and abs(a - b) < 1e-6})
    n_err = sum(len(v) for v in errors.values())
    print(json.dumps({"status": "success" if n_err == 0 else "errors_found", "total_formulas": nform, "total_errors": n_err,
                      "error_summary": {k: {"count": len(v), "locations": v[:20]} for k, v in errors.items()},
                      "football_field": table, "sensitivity_checks": checks}, indent=1, default=str))
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main()
