"""SEC EDGAR company facts (free, official). Covers companies that file 10-K/10-Q or 20-F with the SEC.

Limits: 20-F filers give annual data only, and amounts a company tags with its own custom tag are absent here.
"""
import datetime as dt
import json
import os

from .base import AVERAGES, FIELDS, SUMS, NotCovered, Statement, days, fresh_shares, get_json, missing_notes

TAGS = {
    "us-gaap": {
        "cost": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
        "gross": ["GrossProfit"],
        "op": ["OperatingIncomeLoss"],
        "da": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization"],
        "sbc": ["ShareBasedCompensation"],
        "interest": ["InterestExpense", "InterestExpenseNonoperating"],
        "tax": ["IncomeTaxExpenseBenefit"],
        "ocf": ["NetCashProvidedByUsedInOperatingActivities"],
        "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
        "cash": ["CashAndCashEquivalentsAtCarryingValue"],
        "st_investments": ["MarketableSecuritiesCurrent", "ShortTermInvestments",
                           "AvailableForSaleSecuritiesDebtSecuritiesCurrent", "OtherShortTermInvestments",
                           "DebtSecuritiesAvailableForSaleExcludingAccruedInterestCurrent",
                           "DebtSecuritiesCurrent"],
        "minority": ["MinorityInterest"],
        "diluted_shares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
    },
    "ifrs-full": {
        "cost": ["CostOfSales"],
        "gross": ["GrossProfit"],
        "op": ["ProfitLossFromOperatingActivities"],
        "da": ["AdjustmentsForDepreciationAndAmortisationExpense", "DepreciationAndAmortisationExpense"],
        "sbc": ["AdjustmentsForSharebasedPayments", "ExpenseFromSharebasedPaymentTransactionsWithEmployees"],
        "interest": ["InterestExpense", "FinanceCosts"],
        "tax": ["IncomeTaxExpenseContinuingOperations"],
        "ocf": ["CashFlowsFromUsedInOperatingActivities"],
        "capex": ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"],
        "cash": ["CashAndCashEquivalents"],
        "st_investments": ["CurrentInvestments", "ShorttermDepositsNotClassifiedAsCashEquivalents"],
        "minority": ["NoncontrollingInterests"],
        "diluted_shares": ["AdjustedWeightedAverageShares"],
    },
}
ADDED_UP = "Depreciation + AmortizationOfIntangibleAssets"  # can leave out other amortization
REVENUE = {"us-gaap": ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"),
           "ifrs-full": ("Revenue", "RevenueFromContractsWithCustomers")}


def contact():
    """The SEC asks automated clients for a contact address. It is sent to sec.gov only."""
    if os.environ.get("SEC_CONTACT"):
        return os.environ["SEC_CONTACT"]
    home = os.environ.get("VJ_DIR") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(home, "watchlist.json")) as f:
        return json.load(f)["owner_email"]


class _Facts:
    """One company's facts in one taxonomy and currency. For the same period the latest filing wins."""

    def __init__(self, tags, currency):
        self.tags, self.currency, self.cache = tags, currency, {}

    def facts(self, tag):
        if tag not in self.cache:
            units, best = self.tags.get(tag, {}).get("units", {}), {}
            for f in units.get("shares" if "Shares" in tag and "shares" in units else self.currency, []):
                k = (f.get("start"), f["end"])
                if k not in best or f["filed"] > best[k][1]:
                    best[k] = (f["val"], f["filed"])
            self.cache[tag] = best
        return self.cache[tag]

    def level(self, tag, end):
        return self.facts(tag).get((None, end))

    def spans(self, tag, lo, hi):
        """{end: (value, filed)} for durations of lo..hi days."""
        return {e: v for (s, e), v in self.facts(tag).items() if s and lo <= days(s, e) <= hi}

    def period(self, tag, period, subtract=True):
        if period == "annual":
            return self.spans(tag, 350, 380)
        out, f = {}, self.facts(tag)
        if subtract:
            for (s, e), (v, filed) in f.items():
                for (s2, e2), (v2, filed2) in f.items():
                    if s and s == s2 and 80 <= days(e2, e) <= 105:
                        out[e] = (v - v2, max(filed, filed2))
        out.update(self.spans(tag, 80, 105))  # a reported quarter beats a calculated one
        return out


class Edgar:
    name = "edgar"

    def __init__(self, get=None):
        self._get = get or (lambda url: get_json(url, f"valuation-job/1.0 {contact()}"))
        self._ciks, self._companies = None, {}

    def _company(self, sym):
        if not sym.sec_filer:
            raise NotCovered(f"edgar: {sym.ticker} ({sym.yahoo}) is not a US listing")
        if self._ciks is None:
            rows = self._get("https://www.sec.gov/files/company_tickers.json").values()
            self._ciks = {r["ticker"]: r["cik_str"] for r in rows}
        if sym.ticker not in self._ciks:
            raise NotCovered(f"edgar: no SEC company number for {sym.ticker}")
        cik = self._ciks[sym.ticker]
        if cik not in self._companies:
            self._companies[cik] = self._get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")["facts"]
        return self._companies[cik]

    @staticmethod
    def _pick(facts):
        """The taxonomy and currency with the newest revenue; on a tie, the one used most."""
        best = None
        for tax, tags in REVENUE.items():
            for t in tags:
                for cur, rows in facts.get(tax, {}).get(t, {}).get("units", {}).items():
                    key = (max((r["end"] for r in rows), default=""), len(rows))
                    if best is None or key > best[0]:
                        best = (key, tax, cur)
        if best is None:
            raise NotCovered("edgar: no revenue tag")
        return best[1], best[2]

    @staticmethod
    def _revenue(f, tax, period):
        total, contract = (f.period(t, period) for t in REVENUE[tax])
        out = {}
        for e in set(total) | set(contract):
            t, c = total.get(e), contract.get(e)
            # Same figure twice: take the contract tag, some companies round the total. Otherwise the total is wider.
            use_c = t is None or (c is not None and abs(t[0] - c[0]) <= 0.005 * abs(t[0]))
            hit = c if use_c else t
            if hit[0]:  # some annual filings tag a total of 0 beside the real lines
                out[e] = (*hit, REVENUE[tax][1 if use_c else 0])
        return out

    @staticmethod
    def _debt(f, tax, end):
        """((value, filed, tags) or None, sure?). Not sure = the part due within a year is not tagged."""
        def first(*tags):
            return next(((*f.level(t, end), t) for t in tags if f.level(t, end)), None)

        def total(*parts):
            parts = [p for p in parts if p]
            return sum(p[0] for p in parts), max(p[1] for p in parts), " + ".join(p[2] for p in parts)
        if tax == "ifrs-full":
            cur = first("CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings")
            non = first("LongtermBorrowings", "NoncurrentPortionOfNoncurrentBorrowings")
            return (total(cur, non), True) if cur and non else (first("Borrowings"), True)
        short = first("ShortTermBorrowings", "CommercialPaper")
        part = first("LongTermDebtCurrent")
        if part and short and part[0] == short[0]:
            short = None  # one loan under two tags
        cur = first("DebtCurrent") or (total(part, short) if part else None)
        non, whole = first("LongTermDebtNoncurrent"), first("LongTermDebt")
        if cur and not non and not whole:
            non = first("LongTermDebtAndCapitalLeaseObligations")
        if cur and non:
            return total(cur, non), True
        if whole and not (cur and cur[0]):  # with a current part as well, 'LongTermDebt' may or may not include it
            return total(whole, short), True
        return (total(non, short), False) if non else (None, True)

    def statements(self, sym, period, limit):
        facts = self._company(sym)
        tax, cur = self._pick(facts)
        f = _Facts(facts[tax], cur)
        revenue = self._revenue(f, tax, period)
        flows = {k: [(t, f.period(t, period, subtract=k in SUMS)) for t in TAGS[tax][k]]
                 for k in SUMS + AVERAGES if k != "revenue"}
        if "da" in flows and tax == "us-gaap":
            dep, amo = (f.period(t, period) for t in ("Depreciation", "AmortizationOfIntangibleAssets"))
            flows["da"].append((ADDED_UP, {
                e: (dep[e][0] + amo[e][0], max(dep[e][1], amo[e][1])) for e in set(dep) & set(amo)}))
        out = []
        ends = set(revenue) | {e for _, p in flows["ocf"] for e in p}
        for end in sorted(ends)[-limit:]:
            v, raw, filed, notes, conflicts = dict.fromkeys(FIELDS), {}, [], [], {}

            def put(k, hit):
                if hit:
                    v[k], raw[k] = hit[0], hit[2]
                    filed.append(hit[1])
            put("revenue", revenue.get(end))
            for k, tags in flows.items():
                put(k, next(((*p[end], t) for t, p in tags if end in p), None))
            for k in ("cash", "minority"):
                put(k, next(((*f.level(t, end), t) for t in TAGS[tax][k] if f.level(t, end)), None))
            hits = [(*f.level(t, end), t) for t in TAGS[tax]["st_investments"] if f.level(t, end)]
            if hits and tax == "ifrs-full":  # two separate balance-sheet lines, not two names for one
                put("st_investments", (sum(h[0] for h in hits), max(h[1] for h in hits), " + ".join(h[2] for h in hits)))
            elif hits:
                put("st_investments", hits[0])
                if hits[0][2] == "DebtSecuritiesCurrent":
                    conflicts["st_investments"] = (hits[0][0], None)
                    notes.append("short-term investments may leave out listed shares")
            else:
                notes.append("no short-term investments tagged; none counted")
                before = [(e, x[0]) for t in TAGS[tax]["st_investments"] for (s, e), x in f.facts(t).items()
                          if not s and x[0] and 0 < days(e, end) <= 400]
                if before:  # they rarely vanish; more likely the company changed its tag
                    conflicts["st_investments"] = (None, max(before)[1])
            debt, sure = self._debt(f, tax, end)
            put("debt", debt)
            if not sure:
                conflicts["debt"] = (debt[0], None)
                notes.append("debt due within a year not tagged")
            if v["debt"] is None:
                notes.append("borrowings not fully tagged")
            notes += missing_notes(v)
            if v["gross"] is None and None not in (v["revenue"], v["cost"]):
                v["gross"], raw["gross"] = v["revenue"] - v["cost"], "revenue - cost"
            out.append(Statement(end=end, period=period, currency=cur, source=self.name, values=v,
                                 filed=max(filed), raw=raw, notes=notes, conflicts=conflicts))
        return out

    def shares(self, sym, today=None):
        facts = self._company(sym)
        rows = [(r["end"], r["filed"], r["val"], t)
                for tax, t in (("dei", "EntityCommonStockSharesOutstanding"), ("us-gaap", "CommonStockSharesOutstanding"))
                for r in facts.get(tax, {}).get(t, {}).get("units", {}).get("shares", [])]
        if not rows:
            raise NotCovered(f"edgar: no share count for {sym.ticker}")
        end, _, val, tag = max(rows)
        return fresh_shares(val, end, f"edgar {tag}", today or dt.date.today())
