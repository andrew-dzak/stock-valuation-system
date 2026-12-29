"""Yahoo access code (crumb): retries, and what both callers do when it never comes. No network."""
import io
import json
import os
import sys
import urllib.error

import pytest

VJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, VJ)
import forecast_checks as fc  # noqa: E402
import scorecard as sc  # noqa: E402
from providers import yahoo  # noqa: E402


@pytest.fixture
def net(monkeypatch):
    """Answers for getcrumb and for the data page, used in order; returns the sessions opened and the waits."""
    seen = {"sessions": 0, "waits": [], "crumb": [], "data": []}

    class Opener:
        def open(self, url, timeout):
            if "fc.yahoo.com" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            a = seen["crumb" if "getcrumb" in url else "data"].pop(0)
            if isinstance(a, Exception):
                raise a
            return io.BytesIO(a)

    def build(*_):
        seen["sessions"] += 1
        return Opener()
    monkeypatch.setattr(yahoo.urllib.request, "build_opener", build)
    monkeypatch.setattr(yahoo.time, "sleep", seen["waits"].append)
    return seen


def test_first_try_does_not_wait(net):
    net["crumb"] = [b"aB3/x.yZ9\n"]
    assert yahoo.crumb_session()[1] == "aB3/x.yZ9"
    assert net["sessions"] == 1 and net["waits"] == []


@pytest.mark.parametrize("bad", [OSError("reset"), b"", b"<html>busy</html>", b"Too Many Requests", b'{"finance":1}',
                                 urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None)])
def test_bad_answer_is_retried_with_a_new_cookie(net, bad):
    net["crumb"] = [bad, b"goodcrumb"]
    assert yahoo.crumb_session()[1] == "goodcrumb"
    assert net["sessions"] == 2 and net["waits"] == [3]


def test_gives_up_after_three_tries_and_callers_report_it(net):
    net["crumb"] = [OSError("down")] * 6
    data, errors = fc.fetch({"AAA": "AAA", "BBB": "BBB"})
    assert data == {} and errors == dict.fromkeys(("AAA", "BBB"), "OSError: down")
    assert net["sessions"] == 3 and net["waits"] == [3, 10]
    assert sc.forward_eps(["AAA"]) == {}
    assert net["crumb"] == []


def test_scorecard_retries_the_eps_page(net):
    ok = json.dumps({"quoteResponse": {"result": [{"symbol": "AAA", "epsForward": 2.5}, {"symbol": "BBB"}]}}).encode()
    net["crumb"], net["data"] = [b"goodcrumb"], [OSError("reset"), ok]
    assert sc.forward_eps(["AAA", "BBB"]) == {"AAA": 2.5}
