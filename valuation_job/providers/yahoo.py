"""Yahoo Finance (free, unofficial: it can change or stop without notice). Fundamentals, prices and FX.

Limits: no diluted share counts, dates are rounded to the month end, and its revenue can leave out 'other revenue'.
"""
import datetime as dt
import http.cookiejar
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from .base import FIELDS, NotCovered, Price, Rate, Statement, fresh_shares, get_json, missing_notes

HOST = "https://query1.finance.yahoo.com"
NAMES = {
    "revenue": ["TotalRevenue", "OperatingRevenue"],
    "cost": ["CostOfRevenue"],
    "gross": ["GrossProfit"],
    "op": ["OperatingIncome"],
    "da": ["ReconciledDepreciation", "DepreciationAndAmortization"],
    "sbc": ["StockBasedCompensation"],
    "interest": ["InterestExpense"],
    "tax": ["TaxProvision"],
    "ocf": ["OperatingCashFlow"],
    "capex": ["PurchaseOfPPE", "CapitalExpenditure"],  # the second one can include intangibles
    "cash": ["CashAndCashEquivalents"],
    "minority": ["MinorityInterest"],
    "diluted_shares": ["DilutedAverageShares"],
}
EXTRA = ["CashCashEquivalentsAndShortTermInvestments", "CurrentDebt", "LongTermDebt", "OrdinarySharesNumber"]
ALL = [n for names in NAMES.values() for n in names] + EXTRA

CRUMB_WAITS = (3, 10)  # seconds before the second and third try


def crumb_session():
    """(opener with Yahoo's cookie, access code) for the pages that need one. Three tries, each with a new cookie."""
    for wait in (*CRUMB_WAITS, None):
        try:
            op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            op.addheaders = [("User-Agent", "Mozilla/5.0")]
            try:
                op.open("https://fc.yahoo.com", timeout=15)
            except urllib.error.HTTPError:
                pass  # sets the cookie even when it answers 404
            crumb = op.open(f"{HOST}/v1/test/getcrumb", timeout=15).read().decode().strip()
            if not re.fullmatch(r"[^\s<>{}]{5,40}", crumb):  # empty, or an error page sent as a normal answer
                raise ValueError(f"no access code from Yahoo, got {crumb[:40]!r}")
            return op, crumb
        except Exception:
            if wait is None:
                raise
            time.sleep(wait)


class Yahoo:
    name = "yahoo"

    def __init__(self, get=None):
        self._get = get or (lambda url: get_json(url, "Mozilla/5.0"))

    def _series(self, sym, period):
        """{end date: {field name: (value, currency)}}"""
        url = (f"{HOST}/ws/fundamentals-timeseries/v1/finance/timeseries/{urllib.parse.quote(sym.yahoo)}"
               f"?type={','.join(period + n for n in ALL)}&period1=1483228800&period2={int(time.time())}")
        out = {}
        for r in self._get(url)["timeseries"]["result"] or []:
            key = r["meta"]["type"][0]
            for p in r.get(key) or []:
                if p:
                    out.setdefault(p["asOfDate"], {})[key[len(period):]] = (p["reportedValue"]["raw"], p.get("currencyCode"))
        return out

    def statements(self, sym, period, limit):
        series = self._series(sym, period)
        out = []
        for end in [e for e in sorted(series) if any(n in series[e] for n in NAMES["revenue"])][-limit:]:
            s, v, raw, notes = series[end], dict.fromkeys(FIELDS), {}, []
            for k, names in NAMES.items():
                n = next((n for n in names if n in s), None)
                if n:
                    v[k], raw[k] = s[n][0], n
            if v["capex"] is not None:
                v["capex"] = -v["capex"]  # Yahoo shows money paid out as negative
            both = "CashCashEquivalentsAndShortTermInvestments"
            if both in s and v["cash"] is not None:
                v["st_investments"], raw["st_investments"] = s[both][0] - v["cash"], f"{both} - CashAndCashEquivalents"
            else:
                notes.append("no short-term investments shown; none counted")
            # TotalDebt is not used: it includes operating leases.
            if "CurrentDebt" in s and "LongTermDebt" in s:
                v["debt"], raw["debt"] = s["CurrentDebt"][0] + s["LongTermDebt"][0], "CurrentDebt + LongTermDebt"
            else:
                notes.append("current and long-term debt not both shown")
            notes += missing_notes(v)
            cur = s[raw["revenue"]][1]
            out.append(Statement(end=end, period=period, currency=cur, source=self.name, values=v, raw=raw, notes=notes))
        return out

    def shares(self, sym, today=None):
        rows = [(e, s["OrdinarySharesNumber"][0]) for e, s in self._series(sym, "quarterly").items()
                if "OrdinarySharesNumber" in s]
        if not rows:
            raise NotCovered(f"yahoo: no share count for {sym.ticker}")
        end, val = max(rows)
        return fresh_shares(val, end, "yahoo OrdinarySharesNumber", today)

    def _chart(self, code, start, end):
        t = [int(dt.datetime.combine(d, dt.time(), dt.timezone.utc).timestamp()) for d in (start, end)]
        url = f"{HOST}/v8/finance/chart/{urllib.parse.quote(code)}?interval=1d&period1={t[0]}&period2={t[1]}"
        r = self._get(url)["chart"]["result"][0]
        off, cur = r["meta"].get("gmtoffset", 0), r["meta"]["currency"]
        return [Price(dt.datetime.fromtimestamp(ts + off, dt.timezone.utc).date().isoformat(), c, cur)
                for ts, c in zip(r.get("timestamp") or [], r["indicators"]["quote"][0].get("close") or []) if c is not None]

    def closes(self, sym, start):
        """Daily closes, oldest first. During market hours the last one is the live price."""
        return self._chart(sym.yahoo, start, dt.date.today() + dt.timedelta(days=1))

    def fx(self, pair, on):
        """Units of the second currency per one of the first, e.g. EURUSD, on that day or the last trading day before."""
        rows = [p for p in self._chart(pair + "=X", on - dt.timedelta(days=10), on + dt.timedelta(days=1))
                if p.date <= on.isoformat()]
        if not rows or (on - dt.date.fromisoformat(rows[-1].date)).days > 5:
            raise NotCovered(f"yahoo: no {pair} rate near {on}")
        return Rate(pair, rows[-1].close, rows[-1].date, self.name)
