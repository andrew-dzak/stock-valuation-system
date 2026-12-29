"""Chip-cycle check: normal margin from reported years, and Base revalued at that margin."""
import os, sys
from types import SimpleNamespace as NS
import pytest

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [VJ, os.path.join(VJ, "builders"), os.path.join(VJ, "tests")]
import cycle  # noqa: E402
from diagnostics import eval_dcf  # noqa: E402
from sync_diagnostics import sync  # noqa: E402
from test_sync_diagnostics import saved  # noqa: E402
from test_top3_upgrades import _syn_cfg  # noqa: E402

Y = lambda *m: [{"end": str(2010 + i), "margin": x} for i, x in enumerate(m)]


def test_margins_correct_one_offs_fill_revenue_and_skip_gaps():
    S = lambda end, rev, op, da: NS(end=end, revenue=rev, op=op, da=da)
    got = cycle.margins([S("a", 100e6, 10e6, 10e6), S("b", 100e6, 50e6, 10e6), S("c", None, 10e6, 10e6), S("d", None, 1e6, 1e6),
                         S("e", 100e6, None, 5e6), S("f", 100e6, 5e6, None)], {"one_off": {"b": 30}, "revenue": {"c": 200}})
    assert got == [{"end": "a", "margin": 0.2}, {"end": "b", "margin": 0.3}, {"end": "c", "margin": 0.1}]
    assert len(cycle.margins([S(str(i), 1e6, 1e5, 0) for i in range(20)], {})) == cycle.WINDOW


def test_check_flags_boom_margins_and_revalues_base():
    cfg = _syn_cfg()
    r = eval_dcf(cfg)
    top = r["ebitdas"][-1] / r["revs"][-1]
    same = cycle.check(cfg, Y(*[top] * 6))  # the synthetic Base has one margin throughout
    assert same["value_at_normal"] == pytest.approx(r["px"], abs=0.01) and not same["high"] and not same["above_peak"]
    hot = cycle.check(cfg, Y(*[top - 0.12] * 6))
    assert hot["high"] and hot["above_peak"] and hot["value_at_normal"] == pytest.approx(eval_dcf(cfg, dm=-0.12)["px"], abs=0.01)
    cfg2 = _syn_cfg()
    cfg2["cases"]["BASE"]["v"][1] = [0.4, 0.45, 0.5, 0.55, 0.6]  # rising margins: every year is set to normal
    assert cycle.check(cfg2, Y(*[top] * 6))["value_at_normal"] == pytest.approx(r["px"], abs=0.01)


def test_check_short_history_gives_no_verdict():
    assert cycle.check(_syn_cfg(), Y(.1, .2, .3, .4, .5)) == {"years": 5}


def test_sync_adds_cycle_only_for_listed_stocks():
    cfg = _syn_cfg()
    for hist, want in (({"TST": {"years": Y(*[.1] * 6)}}, True), ({}, False)):
        wl = {"stocks": [saved(cfg)]}
        sync(wl, lambda t: cfg, {}, "2026-12-29", None, hist)
        assert bool(wl["stocks"][0]["diagnostics"].get("cycle")) is want


def test_no_list_means_no_check_and_removed_stocks_are_dropped(tmp_path, monkeypatch):
    monkeypatch.setattr(cycle, "VJ", str(tmp_path))
    monkeypatch.setattr(cycle, "INPUTS", str(tmp_path / "cycle_inputs.json"))
    monkeypatch.setattr(cycle, "HISTORY", str(tmp_path / "cycle_history.json"))
    (tmp_path / "watchlist.json").write_text('{"stocks": []}')
    (tmp_path / "cycle_history.json").write_text('{"OLD": {"fetched": "2026-01-01", "years": []}}')
    assert cycle.main([]) == 0 and (tmp_path / "cycle_history.json").read_text().strip() == "{}"
