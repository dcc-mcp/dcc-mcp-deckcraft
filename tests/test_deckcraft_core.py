import hashlib
import io
import json
import socket
import sys
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Event, RLock

import pytest

from dcc_mcp_deckcraft import NativeSession, policy
from dcc_mcp_deckcraft import native as native_module
from dcc_mcp_deckcraft import server as server_module
from dcc_mcp_deckcraft.server import DeckCraftMcpServer


class CoreClient:
    def __init__(self, url):
        self.url, self.session, self.counter = url, None, 0

    def rpc(self, method, params):
        self.counter += 1
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        request = urllib.request.Request(
            self.url,
            headers=headers,
            data=json.dumps({"jsonrpc": "2.0", "id": self.counter, "method": method, "params": params}).encode(),
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            self.session = response.headers.get("Mcp-Session-Id", self.session)
            return json.load(response)["result"]

    def call(self, name, arguments=None):
        result = self.rpc("tools/call", {"name": name, "arguments": arguments or {}})
        assert not result.get("isError"), result
        return result.get("structuredContent") or json.loads(result["content"][0]["text"])

    def tools(self):
        tools, cursor, seen = [], None, set()
        for _ in range(32):
            page = self.rpc("tools/list", {"cursor": cursor} if cursor else {})
            tools.extend(page["tools"])
            assert len(tools) <= 1024
            cursor = page.get("nextCursor")
            if not cursor:
                return tools
            assert cursor not in seen
            seen.add(cursor)
        raise AssertionError("tools/list exceeds32pages")


def unique_name(tools, suffix):
    names = [row["name"] for row in tools if row["name"] == suffix or row["name"].endswith("__" + suffix)]
    assert len(names) == 1
    return names[0]


def test_core_discovery_resolves_later_page_and_rejects_cross_page_ambiguity():
    client = CoreClient("fixture://not-network")
    pages = iter(
        [
            {"tools": [{"name": "load_skill"}], "nextCursor": "later"},
            {"tools": [{"name": "deckcraft_core__native_call"}]},
        ]
    )
    client.rpc = lambda *_: next(pages)
    assert unique_name(client.tools(), "native_call") == "deckcraft_core__native_call"
    pages = iter(
        [
            {"tools": [{"name": "native_call"}], "nextCursor": "later"},
            {"tools": [{"name": "deckcraft_core__native_call"}]},
        ]
    )
    client.rpc = lambda *_: next(pages)
    with pytest.raises(AssertionError):
        unique_name(client.tools(), "native_call")


@pytest.mark.parametrize("mode", ["cursor_loop", "page_limit", "tool_limit"])
def test_core_discovery_is_bounded_without_network(mode):
    client = CoreClient("fixture://not-network")
    count = 0

    def page(*_):
        nonlocal count
        count += 1
        if mode == "tool_limit":
            return {"tools": [{"name": "inert"}] * 1025}
        return {"tools": [], "nextCursor": "same" if mode == "cursor_loop" else str(count)}

    client.rpc = page
    with pytest.raises(AssertionError):
        client.tools()
    assert count <= 32


@pytest.fixture
def fake_native(monkeypatch):
    real_session = native_module.ManagedMcpSession
    configurations = []

    def session(config):
        configurations.append(config)
        return real_session(
            replace(
                config, binary=Path(sys.executable), args=[str(Path(__file__).with_name("deckcraft_fake_native.py"))]
            )
        )

    monkeypatch.setattr(native_module, "ManagedMcpSession", session)
    return configurations


def test_core_http_skill_routing_uses_owned_persistent_headless_session(fake_native, monkeypatch, tmp_path):
    captured = []
    original = server_module.DccServerOptions.from_env

    def options(*args, **kwargs):
        configured = original(*args, **kwargs)
        captured.append(configured)
        return configured

    monkeypatch.setattr(server_module.DccServerOptions, "from_env", options)
    instance = DeckCraftMcpServer(cli=sys.executable, workspace=tmp_path, registry_dir=str(tmp_path / "registry"))
    try:
        handle = instance.start(install_atexit_hook=False)
        assert captured[0].instance_type == "standalone" and captured[0].diagnostics.dcc_pid is None
        assert captured[0].gateway.port == 0 and captured[0].gateway.remote_port == 0
        assert captured[0].gateway.remote_host == "127.0.0.1"
        (config,) = fake_native
        assert config.product == "deckcraft" and list(config.args) == [
            "mcp",
            "--automation-read-root",
            str(instance.native.workspace.private),
            "--automation-write-root",
            str(instance.native.workspace.private),
        ]
        client = CoreClient(handle.mcp_url())
        initialized = client.rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "deckcraft-source-test", "version": "1"},
            },
        )
        assert initialized["serverInfo"]["name"] == "dcc-mcp-deckcraft"
        loaded = client.call(unique_name(client.tools(), "load_skill"), {"skill_name": "deckcraft-core"})
        assert loaded["loaded"] and loaded["tool_count"] == 3
        listed = client.tools()
        selected = {name: unique_name(listed, name) for name in ("native_call", "native_describe", "native_tools")}
        hints = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")
        for name in selected:
            tool = next(row for row in listed if row["name"] == selected[name])
            assert [tool["annotations"][key] for key in hints] == (
                [False, True, False, False] if name == "native_call" else [True, False, True, False]
            )
            if name != "native_tools":
                assert tool["inputSchema"]["required"] == ["name"]
                assert tool["inputSchema"]["additionalProperties"] is False
        tools = client.call(selected["native_tools"])
        assert tools["server_info"]["name"] == "deckcraft"
        assert any(row["name"] == "run_command" and not row["adapter_callable"] for row in tools["tools"])
        first = client.call(selected["native_call"], {"name": "inspect_document"})
        second = client.call(selected["native_call"], {"name": "inspect_document"})
        assert json.loads(first["native"]["content"][0]["text"])["calls"] == 1
        assert json.loads(second["native"]["content"][0]["text"])["calls"] == 2
        rejected = client.rpc(
            "tools/call",
            {
                "name": selected["native_call"],
                "arguments": {"name": "run_command", "arguments": {"command": "file.save"}},
            },
        )
        assert rejected.get("isError")
    finally:
        instance.stop()
    assert instance.native.state == "closed"
    with socket.socket() as probe:
        assert probe.connect_ex(("127.0.0.1", handle.port)) != 0


def test_location_hint_does_not_advertise_native_readiness(monkeypatch, tmp_path):
    def refused(_self):
        raise RuntimeError("native handshake refused")

    monkeypatch.setattr(NativeSession, "list_tools", refused)
    instance = DeckCraftMcpServer(cli=sys.executable, workspace=tmp_path, registry_dir=str(tmp_path / "registry"))
    with pytest.raises(RuntimeError, match="handshake refused"):
        instance.start(install_atexit_hook=False)
    assert instance._handle is None and instance.native.state == "closed"


def test_concurrent_save_serializes_preflight_through_publication(monkeypatch, tmp_path):
    # Simulate a serialized transport that pauses before its first native
    # write. Without the product lock, caller2 preflights the same still-free
    # name, then waits on the transport with that stale admission result.
    monkeypatch.setattr(policy, "require_publication_support", lambda: None)
    session = NativeSession(native_module.SessionConfig(cli=sys.executable, workspace=tmp_path))
    native_started, release, second_started, second_preflight = Event(), Event(), Event(), Event()
    wire_lock = RLock()
    original_prepare = native_module.prepare_call
    prepared = []

    def prepare(*args):
        prepared.append(True)
        if len(prepared) > 1:
            second_preflight.set()
        return original_prepare(*args)

    def native_call(_name, arguments):
        with wire_lock:
            native_started.set()
            assert release.wait(8)
            from test_deckcraft_admission import pptx_parts

            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                for name, data in pptx_parts():
                    archive.writestr(name, data)
            Path(arguments["path"]).write_bytes(buffer.getvalue())
            return {"isError": False, "content": []}

    def publish(name, data):
        target = session.workspace.root / name
        target.write_bytes(data)
        return {"path": str(target), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}

    monkeypatch.setattr(native_module, "prepare_call", prepare)
    monkeypatch.setattr(session.session, "call", native_call)
    # Pure concurrency fixture; descriptor admission has separate POSIX tests.
    monkeypatch.setattr(session.workspace, "read_private", lambda name: session.workspace.path(name).read_bytes())
    monkeypatch.setattr(session.workspace, "publish_snapshot", publish)

    def second_save():
        second_started.set()
        return session.call("save_presentation", {"path": "shared.pptx"})

    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(session.call, "save_presentation", {"path": "shared.pptx"})
            assert native_started.wait(8)
            second = workers.submit(second_save)
            try:
                assert second_started.wait(8)
                assert not second_preflight.wait(0.2)
                assert not second.done()
            finally:
                release.set()
            assert first.result(timeout=10)["ok"]
            with pytest.raises(FileExistsError):
                second.result(timeout=10)
    finally:
        release.set()
        session.close()
