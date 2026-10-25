import hashlib
import os
from types import SimpleNamespace

import pytest

from dcc_mcp_deckcraft import admission, native, server
from dcc_mcp_deckcraft.sdk import NativeOutcomeUnknown
from dcc_mcp_deckcraft.workspace import Workspace


@pytest.mark.skipif(os.name != "posix", reason="descriptor publication contract is POSIX-only")
def test_publication_keeps_exact_admitted_snapshot_and_never_overwrites(tmp_path):
    workspace = Workspace(tmp_path)
    workspace.path("result.pptx").write_bytes(b"admitted")
    snapshot = workspace.read_private("result.pptx")
    workspace.path("result.pptx").write_bytes(b"changed")
    receipt = workspace.publish_snapshot("result.pptx", snapshot)
    assert (tmp_path / "result.pptx").read_bytes() == snapshot
    assert receipt["sha256"] == hashlib.sha256(snapshot).hexdigest()
    with pytest.raises(FileExistsError):
        workspace.publish_snapshot("result.pptx", snapshot)


@pytest.mark.skipif(os.name != "posix", reason="requires nonblocking no-follow input snapshots")
def test_input_snapshot_rejects_nonregular_links_and_over_limit(tmp_path):
    fifo = tmp_path / "pipe"
    os.mkfifo(fifo)
    with pytest.raises(ValueError, match="bounded regular"):
        admission._snapshot(fifo, 4)
    target = tmp_path / "plain"
    target.write_bytes(b"12345")
    with pytest.raises(ValueError, match="bounded regular"):
        admission._snapshot(target, 4)
    link = tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(OSError):
        admission._snapshot(link, 8)


def test_native_completed_write_bad_package_is_unknown_without_replay_or_publication(monkeypatch):
    raw = {"isError": False, "content": [{"type": "text", "text": '{"saved":true}'}]}
    invalidated, published, calls = [], [], []
    instance = native.NativeSession.__new__(native.NativeSession)
    instance.workspace = SimpleNamespace(
        read_private=lambda *_: b"not a presentation", publish_snapshot=lambda *_: published.append(True)
    )
    instance.session = SimpleNamespace(call=lambda *args: (calls.append(args), raw)[1], invalidate=invalidated.append)
    monkeypatch.setattr(native, "prepare_call", lambda *_: ({"path": "ignored"}, "bad.pptx"))
    with pytest.raises(NativeOutcomeUnknown) as caught:
        instance._call("save_presentation", {})
    assert caught.value.native_result is raw
    assert len(calls) == 1 and invalidated and not published


def test_public_core_skill_error_retains_completed_native_packet_and_unknown_outcome():
    raw = {"content": [{"type": "text", "text": '{"saved":true}'}]}

    def fail(*_):
        exc = NativeOutcomeUnknown("publication uncertain")
        exc.native_result = raw
        raise exc

    token = server.active_server.set(SimpleNamespace(native=SimpleNamespace(call=fail)))
    try:
        result = server.dispatch("native_call", name="save_presentation")
    finally:
        server.active_server.reset(token)
    assert result["success"] is False and result["error"] == "native_outcome_unknown"
    assert result["_meta"]["dcc.native_outcome"] == {
        "outcome": "unknown",
        "replay_allowed": False,
        "native_result": raw,
    }
