"""Helpers shared by every cfg_<ticker>.py."""
import os
SA = "stockanalysis.com/stocks/{}/statistics"
import datetime as _dt
DATE = os.environ.get("VAL_DATE", _dt.date.today().isoformat())
Y5 = [f"FY{y}E" for y in range(2027, 2032)]


def peer(name, tk, rev, gm, ebitda, mcap, ev, ni, px_date=DATE):
    return dict(name=name, tk=tk, rev=rev, gm=gm, ebitda=ebitda, mcap=mcap, ev=ev, ni=ni,
                src=SA.format(tk.lower()), px_date=px_date)


def case(vals, why):
    assert len(vals) == 13 and len(why) == 13
    return dict(v=vals, why=why)


# RF_USD and ERP live in market_inputs.py (yours, not in git): the daily job rewrites RF_USD there.
from market_inputs import ERP, ERP_NOTE, RF_USD, RF_USD_NOTE  # noqa: E402,F401
