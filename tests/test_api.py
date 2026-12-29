import http.client
import io
import json
import urllib.error

import pytest

from bvl_psm import IncompleteDataError, UnreachableError, api


def answers(monkeypatch, *pages):
    requests, pages = [], iter(pages)

    def urlopen(request, timeout):
        requests.append(request)
        page = next(pages)
        if isinstance(page, Exception):
            raise page
        return io.BytesIO(page if isinstance(page, bytes) else json.dumps(page).encode())
    monkeypatch.setattr(api, "urlopen", urlopen)
    return requests


def test_only_table_and_page_are_sent(monkeypatch):
    requests = answers(monkeypatch, {"items": [{"a": 1}, {"a": 2}], "hasMore": True}, {"items": [{"a": 3}], "hasMore": False})
    assert api.fetch("mittel") == [{"a": 1}, {"a": 2}, {"a": 3}]
    assert [r.full_url for r in requests] == [f"https://psm-api.bvl.bund.de/ords/psm/api-v1/mittel/?limit=10000&offset={n}" for n in (0, 2)]
    assert dict(requests[0].header_items()) == {"User-agent": "bvl-psm", "Accept": "application/json"}


@pytest.mark.parametrize("pages", [
    [{"items": [{"a": 1}], "hasMore": True}, {"items": [], "hasMore": True}],
    [{"code": "Error", "message": "maintenance"}], [{"items": None}], [{"items": ["x"]}], [[]], [b"<html>maintenance</html>"], [b"\xff\xfe"],
])
def test_unusable_answers(monkeypatch, pages):
    answers(monkeypatch, *pages)
    with pytest.raises(IncompleteDataError):
        api.fetch("auflagen")


@pytest.mark.parametrize("error", [urllib.error.URLError("no network"), TimeoutError("timed out"), http.client.IncompleteRead(b"")])
def test_unreachable(monkeypatch, error):
    answers(monkeypatch, error)
    with pytest.raises(UnreachableError) as caught:
        api.fetch("auflagen")
    assert caught.value.code == "unreachable" and caught.value.details == {"table": "auflagen"}
