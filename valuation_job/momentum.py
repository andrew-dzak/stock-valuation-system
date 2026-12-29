#!/usr/bin/env python3
"""Model momentum tracker: intrinsic Base-value revision % vs share-price change %.

Reads chronological observations from:
  1. logs/watchlist_prerun_*.json (tagged epoch="no-epoch")
  2. logs/valuation_history.jsonl  (tagged with each row's epoch)
  3. watchlist.json                (tagged with regime.epoch_date)

Uses apples-to-apples regime matching so a change of method
(a new regime.epoch_date in watchlist.json) never shows up as a fake fundamental jump.

Within a regime, Base steps caused by editing the model are left out of base_chg_pct: a changed method fingerprint
(diagnostics.method_id), or an entry in model_edits.json for changes made before fingerprints existed.
raw_base_chg_pct keeps the plain start-to-end change.
"""
import datetime as dt
import glob
import json
import os
import re

DEFAULT_VJ = os.path.dirname(os.path.abspath(__file__))
PRE_EPOCH = "no-epoch"
MIN_SPAN_DAYS = 7


def _load_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _num(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def load_history(vj_dir=None):
    """Return dict[ticker, list[dict]] sorted ascending by date, deduped per (ticker, date)."""
    vj = vj_dir or os.environ.get("VJ_DIR", DEFAULT_VJ)
    by_tk_date = {}

    def add(tk, date_s, bear, base, bull, price, epoch, method=None):
        if not tk or not date_s or base is None:
            return
        by_tk_date.setdefault(tk, {})[str(date_s)] = {
            "date": str(date_s),
            "bear": _num(bear),
            "base": _num(base),
            "bull": _num(bull),
            "price": _num(price),
            "epoch": epoch,
            "method": method,
        }

    # 1. Historical prerun snapshots
    prerun_pat = os.path.join(vj, "logs", "watchlist_prerun_*.json")
    for p in sorted(glob.glob(prerun_pat)):
        m = re.search(r"watchlist_prerun_(\d{4}-\d{2}-\d{2})\.json$", os.path.basename(p))
        if not m:
            continue
        snap_date = m.group(1)
        data = _load_json(p, {}) or {}
        snap_epoch = (data.get("regime") or {}).get("epoch_date") or PRE_EPOCH
        for s in data.get("stocks") or []:
            if isinstance(s, dict):
                add(
                    s.get("ticker"),
                    snap_date,
                    s.get("bear"),
                    s.get("base"),
                    s.get("bull"),
                    s.get("price_at_model"),
                    snap_epoch,
                    (s.get("diagnostics") or {}).get("method"),
                )

    # 2. Append-only valuation history JSONL
    hist_path = os.path.join(vj, "logs", "valuation_history.jsonl")
    if os.path.exists(hist_path):
        try:
            with open(hist_path) as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict):
                        add(
                            row.get("ticker"),
                            row.get("date"),
                            row.get("bear"),
                            row.get("base"),
                            row.get("bull"),
                            row.get("price"),
                            row.get("epoch") or PRE_EPOCH,
                            row.get("method"),
                        )
        except OSError:
            pass

    # 3. Current watchlist.json
    wl = _load_json(os.path.join(vj, "watchlist.json"), {}) or {}
    cur_epoch = (wl.get("regime") or {}).get("epoch_date") or PRE_EPOCH
    for s in wl.get("stocks") or []:
        if isinstance(s, dict) and s.get("model_date"):
            add(
                s.get("ticker"),
                s.get("model_date"),
                s.get("bear"),
                s.get("base"),
                s.get("bull"),
                s.get("price_at_model"),
                cur_epoch,
                (s.get("diagnostics") or {}).get("method"),
            )

    out = {}
    for tk, dmap in by_tk_date.items():
        out[tk] = [dmap[d] for d in sorted(dmap.keys())]
    return out


def _pick_window(points, window_days):
    if not points:
        return None
    end_pt = points[-1]
    end_dt = dt.date.fromisoformat(end_pt["date"])
    cutoff = end_dt - dt.timedelta(days=window_days)
    in_win = [p for p in points if dt.date.fromisoformat(p["date"]) >= cutoff]
    if len(in_win) < 2:
        return None
    return in_win[0], in_win[-1], in_win


def load_edits(vj_dir=None):
    """Return dict[ticker, list[date]] of model edits made before method fingerprints existed."""
    out = {}
    for e in _load_json(os.path.join(vj_dir or os.environ.get("VJ_DIR", DEFAULT_VJ), "model_edits.json"), []) or []:
        out.setdefault(e["ticker"], []).append(e["date"])
    return out


def _clean_change(in_win, edits):
    """(Base change without model-edit steps or None, number of steps left out)."""
    total, kept, skipped, method = 1.0, 0, 0, in_win[0].get("method")
    for a, b in zip(in_win, in_win[1:]):
        m = b.get("method")
        # A snapshot is taken before that day's edits, so an edit on day D first shows in the next point.
        edited = bool(m and method and m != method) or any(a["date"] <= d < b["date"] for d in edits)
        method = m or method
        if edited:
            skipped += 1
        elif not a["base"] or a["base"] <= 0 or b["base"] is None:
            return None, skipped
        else:
            total *= b["base"] / a["base"]
            kept += 1
    return (total - 1.0 if kept else None), skipped


def _compute_from_pts(pts, basis, window_days, edits=()):
    picked = _pick_window(pts, window_days)
    if picked is None:
        return None
    start, end, in_win = picked
    span_days = (dt.date.fromisoformat(end["date"]) - dt.date.fromisoformat(start["date"])).days
    from_base, to_base = start["base"], end["base"]
    from_px, to_px = start["price"], end["price"]
    raw_chg = (to_base / from_base - 1.0) if (from_base and from_base > 0 and to_base is not None) else None
    base_chg, skipped = _clean_change(in_win, edits)
    px_chg = (to_px / from_px - 1.0) if (from_px and from_px > 0 and to_px is not None) else None
    falling_knife = bool(
        base_chg is not None and px_chg is not None and base_chg <= -0.10 and px_chg <= -0.10
    )
    revs = sum(
        1 for i in range(1, len(in_win))
        if in_win[i]["base"] != in_win[i - 1]["base"]
    )
    return {
        "status": "ok",
        "basis": basis,
        "span_days": span_days,
        "from_date": start["date"],
        "to_date": end["date"],
        "from_base": round(from_base, 4) if from_base is not None else None,
        "to_base": round(to_base, 4) if to_base is not None else None,
        "base_chg_pct": round(base_chg, 4) if base_chg is not None else None,
        "raw_base_chg_pct": round(raw_chg, 4) if raw_chg is not None else None,
        "model_edits_excluded": skipped,
        "price_chg_pct": round(px_chg, 4) if px_chg is not None else None,
        "falling_knife": falling_knife,
        "revisions": revs,
    }


def compute_momentum(ticker, history_points, current_stock, regime_epoch=None, window_days=90, edits=()):
    """Compute apples-to-apples Base revision vs price momentum for one ticker."""
    pts = sorted(history_points or [], key=lambda p: p["date"])
    if regime_epoch:
        cur_pts = [p for p in pts if p.get("epoch") == regime_epoch]
        prior_pts = [p for p in pts if p.get("epoch") != regime_epoch]
    else:
        cur_pts = pts
        prior_pts = []

    if len(cur_pts) >= 2:
        span = (dt.date.fromisoformat(cur_pts[-1]["date"]) - dt.date.fromisoformat(cur_pts[0]["date"])).days
        if span >= MIN_SPAN_DAYS:
            res = _compute_from_pts(cur_pts, "current_regime", window_days, edits)
            if res:
                return res

    if len(prior_pts) >= 2:
        res = _compute_from_pts(prior_pts, "prior_regime", window_days, edits)
        if res:
            return res

    return {
        "status": "new",
        "basis": "current_regime" if regime_epoch else "none",
        "span_days": 0,
        "from_date": cur_pts[0]["date"] if cur_pts else None,
        "to_date": cur_pts[-1]["date"] if cur_pts else None,
        "from_base": round(cur_pts[0]["base"], 4) if (cur_pts and cur_pts[0]["base"] is not None) else None,
        "to_base": round(cur_pts[-1]["base"], 4) if (cur_pts and cur_pts[-1]["base"] is not None) else None,
        "base_chg_pct": None,
        "price_chg_pct": None,
        "falling_knife": False,
        "revisions": 0,
    }


def all_momentum(vj_dir=None, window_days=90):
    """Compute momentum dict for every stock in watchlist.json."""
    vj = vj_dir or os.environ.get("VJ_DIR", DEFAULT_VJ)
    wl = _load_json(os.path.join(vj, "watchlist.json"), {}) or {}
    regime_epoch = (wl.get("regime") or {}).get("epoch_date")
    hist = load_history(vj)
    edits = load_edits(vj)
    return {
        s["ticker"]: compute_momentum(
            s["ticker"], hist.get(s["ticker"], []), s, regime_epoch=regime_epoch, window_days=window_days,
            edits=edits.get(s["ticker"], ()),
        )
        for s in (wl.get("stocks") or [])
        if isinstance(s, dict) and s.get("ticker")
    }


if __name__ == "__main__":
    m = all_momentum()
    for tk, info in m.items():
        bc = f"{info['base_chg_pct']*100:+.1f}%" if info["base_chg_pct"] is not None else "n/a"
        pc = f"{info['price_chg_pct']*100:+.1f}%" if info["price_chg_pct"] is not None else "n/a"
        print(f"{tk:6} | {info['status']:3} | {info['basis']:14} | {info['span_days']:2}d | Base {bc:>7} | Px {pc:>7} | knife={info['falling_knife']}")
