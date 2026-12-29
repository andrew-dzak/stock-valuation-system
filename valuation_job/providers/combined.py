"""EDGAR first, gaps filled from Yahoo, and a flag wherever the two disagree.

On a disagreement the EDGAR figure stays, but `conflicts` holds both and `doubtful(figure)` is True: look it up in
the filing before using it. Agreement is good evidence, not proof: two sources can share a mistake.
"""
from .base import NotCovered, days, FIELDS
from .edgar import ADDED_UP, Edgar
from .yahoo import Yahoo

# Only fields both sources define the same way. Operating income and D&A legitimately differ (one-off items).
COMPARED = {"revenue": 0.005, "ocf": 0.02, "capex": 0.02, "cash": 0.02, "st_investments": 0.02, "debt": 0.02,
            "diluted_shares": 0.005}
SMALL = 0.001  # ignore differences below 0.1% of revenue


class Combined:
    name = "combined"

    def __init__(self, first=None, second=None):
        self.first, self.second = first or Edgar(), second or Yahoo()

    def _both(self, ask):
        """[(result, error), ...]; one dead source is noted, two are an error."""
        out = []
        for p in (self.first, self.second):
            try:
                out.append((ask(p), None))
            except Exception as e:
                out.append((None, f"{p.name} unavailable: {e}"))
        if all(e for _, e in out):
            raise NotCovered("; ".join(e for _, e in out))
        return out

    def _merge(self, a, b):
        if a.currency != b.currency:
            a.notes.append(f"{self.second.name} reports in {b.currency}; not used")
            return
        for k in FIELDS:
            x, y = a.values.get(k), b.values.get(k)
            if y is not None:
                a.conflicts.pop(k, None)  # the second source settles it, or a real disagreement is recorded below
            if y is not None and (x is None or a.raw.get(k) == ADDED_UP):
                a.values[k], a.raw[k] = y, f"{self.second.name} {b.raw.get(k, k)}"
            elif y is not None and k in COMPARED:
                gap = abs(x - y)
                floor = 0 if k == "diluted_shares" else SMALL * abs(a.revenue or 0)
                if gap > COMPARED[k] * abs(x) and gap > floor:
                    a.conflicts[k] = (x, y)
        # Drop reasons that no longer hold now the gap is filled.
        fixed = {"no revenue given": "revenue", "borrowings not fully tagged": "debt", "no short-term investments tagged; none counted": "st_investments",
                 "no operating cash flow given": "ocf", "no capex given": "capex", "no cash given": "cash",
                 "no diluted shares given": "diluted_shares"}
        a.notes[:] = [n for n in a.notes if n not in fixed or a.values.get(fixed[n]) is None]
        if "debt" not in a.conflicts:
            a.notes[:] = [n for n in a.notes if n != "debt due within a year not tagged"]

    def statements(self, sym, period, limit):
        (first, e1), (second, e2) = self._both(lambda p: p.statements(sym, period, limit + 2))
        first, second = first or [], list(second or [])
        for a in first:
            b = next((s for s in second if abs(days(s.end, a.end)) <= 20), None)
            if b:
                second.remove(b)
                self._merge(a, b)
            else:
                a.notes.append(f"only one source ({a.source})")
        for b in second:
            b.notes.append(f"only one source ({b.source})")
        out = sorted(first + second, key=lambda s: s.end)[-limit:]
        for s in out:
            s.notes += [e for e in (e1, e2) if e]
        return out

    def shares(self, sym):
        return next(r for r, _ in self._both(lambda p: p.shares(sym)) if r)
