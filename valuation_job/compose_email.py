#!/usr/bin/env python3
"""Builds the daily valuation email.

  python3 -I compose_email.py             write outbox/email_<TODAY>.txt (only if there is something to report)
  python3 -I compose_email.py --for-opus  print the Python sections for Opus's prompt (no file)
"""
import json
import os
import sys
from datetime import date, datetime

VJ = os.environ.get("VJ_DIR", os.path.dirname(os.path.abspath(__file__)))
TODAY = os.environ.get("VAL_TODAY", date.today().isoformat())
DISCLAIMER = "This is an automated model update, not investment advice."


def jload(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def lg(name, default):
    return jload(os.path.join(VJ, "logs", f"{name}_{TODAY}.json"), default)


def as_dict(x):
    return x if isinstance(x, dict) else {}


def as_list(x):
    return x if isinstance(x, list) else []


def stocks_of(wl):
    return {s["ticker"]: s for s in as_list(as_dict(wl).get("stocks")) if isinstance(s, dict) and "ticker" in s}


def num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def f2(x):
    x = num(x)
    return "n/a" if x is None else f"{x:,.2f}"


def arrow(old, new):
    return f"{f2(old)} > {f2(new)}"


def pct(x, signed=True):
    x = num(x)
    if x is None:
        return "n/a"
    return f"{x * 100:+.1f}%" if signed else f"{x * 100:.1f}%"


class Data:
    def __init__(self):
        wl = jload(os.path.join(VJ, "watchlist.json"), {})
        self.owner = as_dict(wl).get("owner_email", "")
        self.regime = as_dict(as_dict(wl).get("regime"))
        self.wl = stocks_of(wl)
        self.pre = stocks_of(jload(os.path.join(VJ, "logs", f"watchlist_prerun_{TODAY}.json"), {}))
        self.route = as_dict(lg("route", {}))
        auto = as_dict(lg("auto", {}))
        self.auto = auto
        self.results = [r for r in as_list(auto.get("results")) if isinstance(r, dict)]
        self.alerts = [a for a in as_list(lg("alert_result", [])) if isinstance(a, dict)]
        check = as_dict(lg("check", {}))
        self.escalate = [e for e in as_list(check.get("escalate")) if isinstance(e, dict)]
        self.note = check.get("email_note") or ""
        self.so = [s for s in as_list(lg("so_result", [])) if isinstance(s, dict)]
        cc = as_dict(lg("crosscheck", {}))
        self.cc_ran = as_list(cc.get("ran"))
        self.cc_flags = as_list(cc.get("new_flags"))
        self.cc_results = as_dict(cc.get("results"))
        self.failures = [str(x) for x in as_list(lg("failures", []))]
        try:
            with open(os.path.join(VJ, "outbox", f"opus_{TODAY}.md")) as f:
                self.opus = f.read().strip()
        except OSError:
            self.opus = ""
        mc = as_dict(lg("model_checks", {}))
        self.checks = [w for w in as_list(mc.get("warnings")) if isinstance(w, dict)]
        self.check_errors = [str(e) for e in as_list(mc.get("errors"))]
        self.check_errors += [f"{t}: exchange rate not checked ({r['fx_error']})" for t, r in
                              as_dict(as_dict(lg("precheck", {})).get("stocks")).items() if as_dict(r).get("fx_error")]
        fc = as_dict(lg("forecast_checks", {}))
        self.forecasts = [w for w in as_list(fc.get("warnings")) if isinstance(w, dict)]
        self.forecast_errors = [str(e) for e in as_list(fc.get("errors"))]
        self.alert_by = {a.get("ticker"): a for a in self.alerts}
        self.price = {r.get("ticker"): r.get("price") for r in self.results if r.get("status") == "OK"}

    def n_ok(self):
        return sum(1 for r in self.results if r.get("status") == "OK")

    def pending(self):
        """[(ticker, live, new, rule, price)] from watchlist pending_trigger plus REFUSED alert results."""
        out = {}
        for t, s in self.wl.items():
            if s.get("pending_trigger") is not None and not s.get("alert_paused"):
                out[t] = (t, s.get("current_trigger"), s.get("pending_trigger"), s.get("trigger_rule", "n/a"))
        for a in self.alerts:
            t = a.get("ticker")
            if a.get("status") == "REFUSED" and t not in out and not self.wl.get(t, {}).get("alert_paused"):
                out[t] = (t, a.get("old"), a.get("new"), self.wl.get(t, {}).get("trigger_rule", "n/a"))
        rows = []
        for t, live, new, rule in out.values():
            price = num(self.price.get(t))
            if price is None:
                price = num(self.wl.get(t, {}).get("price_at_model"))
            rows.append((t, live, new, rule, price))
        return rows

    def has_content(self):
        return bool(self.results or self.alerts or self.so or self.failures or self.escalate or self.opus
                    or any(w.get("new") for w in self.checks + self.forecasts))


# ---- sections -----------------------------------------------------------------------------------

def sec_action(d):
    rows = d.pending()
    if not rows:
        return ""
    lines = ["ACTION NEEDED: ALERT UPDATES PENDING",
             "The alert routine could not be updated automatically. Apply these in an interactive session",
             '("apply the pending triggers"):']
    for t, live, new, rule, price in rows:
        line = f"- {t}: live trigger {f2(live)}, new trigger {f2(new)}, rule: {rule}"
        if num(price) is not None:
            line += f", price {f2(price)}"
            if num(new) is not None and new >= price:
                line += " (new trigger is at or above the current price: fires at next close)"
        lines.append(line)
    return "\n".join(lines)


def sec_opus(d):
    if not d.opus:
        return ""
    return "Opus review (escalated stocks)\n" + d.opus


def table(d):
    hdr = ["Ticker", "Bear old>new", "Base old>new", "Bull old>new", "Price", "Upside", "Trigger old>new", "Alert"]
    rows = []
    for r in d.results:
        if r.get("status") != "OK":
            continue
        t = r.get("ticker")
        pre = d.pre.get(t, {})
        cur = d.wl.get(t, {})
        a = d.alert_by.get(t)
        base, price = num(r.get("base")), num(r.get("price"))
        up = pct(base / price - 1) if base is not None and price else "n/a"
        if a:
            trig = arrow(a.get("old"), a.get("new"))
            st = a.get("status", "n/a")
            if a.get("at_or_above_price"):
                st += " (fires at next close)"
        else:
            trig = f2(cur.get("current_trigger"))
            st = "unchanged"
        rows.append([t, arrow(pre.get("bear"), r.get("bear")), arrow(pre.get("base"), r.get("base")),
                     arrow(pre.get("bull"), r.get("bull")), f2(price), up, trig, st])
    if not rows:
        return ""
    w = [max(len(hdr[i]), *(len(r[i]) for r in rows)) for i in range(len(hdr))]
    fmt = lambda r: "  ".join(c.ljust(w[i]) for i, c in enumerate(r)).rstrip()
    return "\n".join([fmt(hdr), fmt(["-" * x for x in w])] + [fmt(r) for r in rows])


def sec_refresh(d):
    lines = ["Python/Sonnet daily refresh"]
    if not d.results and not d.route:
        lines.append("No refresh data (route/auto files missing)." if not d.results else "")
    tickers = as_dict(d.route.get("tickers"))
    refreshed = [r for r in d.results if r.get("status") == "OK"]
    rm = num(d.regime.get("trigger_multiplier"))
    if rm is not None and abs(rm - 1.0) > 1e-6:
        lines.append(f"Macro regime: {d.regime.get('name', 'active')} ({rm:.2f}x trigger multiplier)")
    if refreshed:
        lines.append("")
        lines.append("Why each stock was refreshed:")
        for r in refreshed:
            t = r.get("ticker")
            info = as_dict(tickers.get(t))
            why = "; ".join(str(x) for x in as_list(info.get("why"))) or r.get("reason") or "n/a"
            lines.append(f"- {t} ({r.get('source', info.get('route', 'auto'))}): {why}")
        lines += ["", table(d)]
        diag_lines = []
        for r in refreshed:
            t = r.get("ticker")
            diag = as_dict(d.wl.get(t, {}).get("diagnostics") or r.get("diagnostics"))
            if not diag:
                continue
            rd = as_dict(diag.get("reverse_dcf"))
            ql = as_dict(diag.get("quality"))
            bits = []
            if rd.get("implied_cagr") is not None:
                gp = f" ({rd['cagr_gap']*100:+.1f}pp)" if num(rd.get("cagr_gap")) is not None else ""
                bits.append(f"mkt-implied {rd['implied_cagr']*100:.1f}% CAGR{gp}")
            elif num(rd.get("implied_rev_scale")) is not None:
                bits.append(f"mkt-implied {rd['implied_rev_scale']:.2f}x Base rev")
            elif rd.get("status"):
                bits.append(f"rev-DCF {rd['status']}")
            if ql.get("grade"):
                fl = ", ".join(as_list(ql.get("flags"))[:2]) or "no flags"
                bits.append(f"quality {ql['grade']} ({fl})")
            mr = as_list(as_dict(diag.get("model_risk")).get("flags"))
            if mr:
                bits.append("model risk: " + ", ".join(mr[:2]))
            ms = as_dict(diag.get("margin_swing"))
            if num(ms.get("low")) is not None and num(ms.get("high")) is not None:
                bits.append(f"margin -/+2pp: Base {ms['low']:+.0%}/{ms['high']:+.0%}" + (" (FRAGILE)" if ms.get("fragile") else ""))
            cy = as_dict(diag.get("cycle"))
            if num(cy.get("normal")) is not None:
                bits.append(f"chip cycle: Base margin {cy['model']:.0%} vs normal {cy['normal']:.0%}, value at normal {f2(cy['value_at_normal'])}"
                            + (" (HIGH)" if cy.get("high") else ""))
            if d.wl.get(t, {}).get("diagnostics_stale"):
                bits.append("OUT OF DATE: " + str(as_dict(d.wl[t]["diagnostics_stale"]).get("reason")))
            if bits:
                diag_lines.append(f"- {t}: " + "; ".join(bits))
        if diag_lines:
            lines += ["", "Diagnostics (Reverse DCF / Quality / Momentum):"] + diag_lines
        notes = []
        for r in refreshed:
            for k in ("input_changes", "proposed_assumption_changes", "concerns", "new_results_or_guidance"):
                v = r.get(k)
                if v:
                    notes.append(f"- {r.get('ticker')} {k.replace('_', ' ')}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}")
        if notes:
            lines += ["", "Helper notes:"] + notes
    elif d.results == []:
        lines.append("No stock was refreshed.")
    if d.auto.get("rf_changed"):
        lines += ["", "Risk-free rate changed: " + str(d.auto.get("rf_note") or "see market_inputs.py (RF_USD)")]
    if d.alerts:
        other = [a for a in d.alerts if a.get("ticker") not in {r.get("ticker") for r in refreshed}]
        if other:
            lines += ["", "Other alert results:"]
            for a in other:
                lines.append(f"- {a.get('ticker')}: {a.get('status')} {arrow(a.get('old'), a.get('new'))} {a.get('detail') or ''}".rstrip())
        for a in d.alerts:
            if a.get("status") in ("REFUSED", "FAILED") and a.get("ticker") in {r.get("ticker") for r in refreshed}:
                lines.append(f"- {a.get('ticker')}: alert {a.get('status')} ({a.get('detail') or 'no detail'})")
    return "\n".join(l for l in lines if l is not None)


def sec_check(d):
    if not d.note and not d.escalate:
        return ""
    lines = ["Sonnet check"]
    if d.note:
        lines.append(d.note)
    if d.escalate:
        lines.append("Escalated to Opus:")
        lines += [f"- {e.get('ticker')}: {e.get('reason', 'n/a')}" for e in d.escalate]
    return "\n".join(lines)


def sec_so(d):
    if not d.so:
        return ""
    lines = ["Second opinion (independent DCF; it did not see our model)"]
    for s in d.so:
        dp = num(s.get("diff_pct"))
        lines.append(f"- {s.get('ticker')} [{s.get('status', 'n/a')}]: our Base {f2(s.get('current_base'))}, "
                     f"second opinion Base {f2(s.get('so_base'))}, diff {pct(dp)}"
                     + (" -> ESCALATED to Opus" if s.get("escalate") else ""))
        if s.get("key_assumptions"):
            ka = s["key_assumptions"]
            lines.append(f"    key assumptions: {ka if isinstance(ka, str) else json.dumps(ka, ensure_ascii=False)}")
        if s.get("model_file"):
            lines.append(f"    file: {s['model_file']}")
    return "\n".join(lines)


def sec_cc(d):
    if not d.cc_ran and not d.cc_results:
        return ""
    lines = ["Cross-checks (other valuation methods vs our DCF)"]
    for t in d.cc_ran or list(d.cc_results):
        r = as_dict(d.cc_results.get(t))
        new = " NEW FLAG" if t in d.cc_flags else ""
        lines.append(f"- {t}: other Bear/Base/Bull {f2(r.get('other_bear'))}/{f2(r.get('other_base'))}/"
                     f"{f2(r.get('other_bull'))}, DCF Base {f2(r.get('dcf_base'))}, gap {pct(r.get('gap_vs_dcf'))}, "
                     f"flag {r.get('flag', 'n/a')}, {r.get('status', 'n/a')}{new}")
    return "\n".join(lines)


def sec_model_checks(d):
    if not d.checks and not d.check_errors:
        return ""
    lines = ["Model input checks (warnings only, nothing was changed)"]
    for w in sorted(d.checks, key=lambda w: not w.get("new")):
        lines.append(f"- {'NEW ' if w.get('new') else ''}{w.get('ticker')} {w.get('kind')}: {w.get('text')}")
    lines += [f"- could not check {e}" for e in d.check_errors]
    return "\n".join(lines)


def sec_forecasts(d):
    if not d.forecasts and not d.forecast_errors:
        return ""
    lines = ["Analyst forecasts vs our base case (warnings only; a reason to look, not to copy the analysts)"]
    lines += [f"- NEW {w.get('ticker')} {w.get('kind')}: {w.get('text')}" for w in d.forecasts if w.get("new")]
    known = [f"{w.get('ticker')} {str(w.get('year_end'))[:7]} {w['gap']:+.0%}" for w in d.forecasts
             if not w.get("new") and num(w.get("gap")) is not None]
    if known:
        lines.append("- sales gaps reported before: " + ", ".join(known))
    lines += [f"- could not check {e}" for e in d.forecast_errors]
    return "\n".join(lines) if len(lines) > 1 else ""


def sec_failed(d):
    failed = [r for r in d.results if r.get("status") == "FAILED"]
    lines = []
    if failed or d.failures:
        lines.append("FAILED items")
        for r in failed:
            lines.append(f"- {r.get('ticker')}: {r.get('reason', 'n/a')} (old values and trigger kept)")
        for f in d.failures:
            lines.append(f"- pipeline: {f}")
    return "\n".join(lines)


def sec_files(d):
    files = []
    for r in d.results:
        if r.get("status") == "OK":
            files += [f"- {r.get('ticker')}: {p}" for p in as_list(r.get("model_files"))]
    if not files:
        return ""
    return "New model files\n" + "\n".join(files)


def join(parts):
    return "\n\n\n".join(p for p in parts if p)


def build(d, for_opus):
    parts = [sec_action(d)]
    if not for_opus:
        parts.append(sec_opus(d))
    parts += [sec_refresh(d), sec_check(d), sec_so(d), sec_cc(d), sec_model_checks(d), sec_forecasts(d), sec_failed(d)]
    if not for_opus:
        parts.append(sec_files(d))
        parts.append(DISCLAIMER)
    return join(parts)


def subject(d):
    s = f"Valuation update {TODAY}: {d.n_ok()} refreshed"
    moved = sum(1 for a in d.alerts if a.get("status") == "MOVED")
    if moved:
        s += f", {moved} alerts moved"
    if d.so:
        s += f", {len(d.so)} second opinions"
    if d.cc_flags:
        s += f", {len(d.cc_flags)} cross-check flags"
    if d.pending():
        s += ", ACTION NEEDED"
    return s


def main(argv):
    d = Data()
    if "--for-opus" in argv:
        print(build(d, True))
        return 0
    if not d.has_content():
        print("no email (quiet day)")
        return 0
    out = os.path.join(VJ, "outbox")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, f"email_{TODAY}.txt")
    if os.path.exists(path):
        path = os.path.join(out, f"email_{TODAY}_{datetime.now().strftime('%H%M')}.txt")
        n = 0
        while os.path.exists(path):
            n += 1
            path = os.path.join(out, f"email_{TODAY}_{datetime.now().strftime('%H%M')}_{n}.txt")
    with open(path, "w") as f:
        f.write(f"To: {d.owner}\nSubject: {subject(d)}\n\n{build(d, False)}\n")
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
