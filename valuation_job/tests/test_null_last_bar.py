"""Yahoo can leave the newest daily bar null after the close ."""
import importlib.util, pathlib
import pytest

JOB = pathlib.Path(__file__).resolve().parent.parent
MON, TUE = 1797258600, 1797345000  # 2026-12-14 and 2026-12-15, 14:30 UTC


def load(rel):
    spec = importlib.util.spec_from_file_location("nb_" + pathlib.Path(rel).stem, JOB / rel)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def res(closes, quote_time):
    return {"timestamp": [MON, TUE], "indicators": {"quote": [{"close": closes}]},
            "meta": {"regularMarketPrice": 198.12, "regularMarketTime": quote_time, "gmtoffset": -18000}}


@pytest.mark.parametrize("rel", ["precheck.py", "builders/auto_inputs.py", "crosscheck/run_crosscheck.py"])
def test_filled_closes(rel):
    f = load(rel).filled_closes
    assert f(res([204.93, None], TUE + 23400)) == [204.93, 198.12]    # null bar, same-day quote: filled
    assert f(res([204.93, None], MON + 23400)) == [204.93, None]      # quote from an earlier day: not used
    assert f(res([204.93, 197.0], TUE + 23400)) == [204.93, 197.0]    # real bar always wins
