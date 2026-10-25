import json
from types import SimpleNamespace

import pytest

from scripts import deckcraft_case_client as client_module
from scripts.deckcraft_case_client import McpClient


class Response:
    def __init__(self, data):
        self.data, self.headers = data, {"Mcp-Session-Id": "fixture-session"}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, size):
        assert size == 4 * 1024 * 1024 + 1
        return self.data


def test_http_case_selects_exact_response_id_from_sse_without_retry(monkeypatch):
    calls = []

    def open_(request, **kwargs):
        calls.append(request)
        assert kwargs["timeout"] == 180
        body = {"id": 1, "result": {"native": "fixture"}}
        return Response(('data: {"method":"notification"}\n\ndata: ' + json.dumps(body) + "\n\n").encode())

    monkeypatch.setattr(client_module.urllib.request, "urlopen", open_)
    client = McpClient("http://127.0.0.1/fixture-never-contacted")
    assert client.request("tools/list", {}) == {"native": "fixture"}
    assert client.session_id == "fixture-session"
    assert len(calls) == 1


@pytest.mark.parametrize("body", [b'{"id":2,"result":{}}', b'data: {"id":1,"result":{}}\ndata: {"id":1,"result":{}}\n'])
def test_http_case_rejects_unmatched_or_duplicate_response_ids(monkeypatch, body):
    monkeypatch.setattr(client_module.urllib.request, "urlopen", lambda *a, **k: Response(body))
    with pytest.raises((RuntimeError, ValueError)):
        McpClient("http://127.0.0.1/fixture-never-contacted").request("tools/list", {})


def test_http_case_tool_catalog_refuses_repeated_cursor(monkeypatch):
    client = McpClient("fixture://not-network")
    monkeypatch.setattr(client, "request", lambda *_: {"tools": [], "nextCursor": "same"})
    with pytest.raises(RuntimeError, match="repeated"):
        client.tools()


def test_http_case_tool_catalog_is_bounded(monkeypatch):
    client = McpClient("fixture://not-network")
    monkeypatch.setattr(client, "request", lambda *_: {"tools": [SimpleNamespace()] * 1025})
    with pytest.raises(RuntimeError, match="1024"):
        client.tools()
