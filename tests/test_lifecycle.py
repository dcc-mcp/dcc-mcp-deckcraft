from types import SimpleNamespace

import pytest

from dcc_mcp_deckcraft import cli, server


def test_constructor_failure_closes_owned_session_before_core_listener(monkeypatch, tmp_path):
    closed = []

    def refuse(*_):
        raise ValueError("explicit staged input refused")

    monkeypatch.setattr(
        server,
        "NativeSession",
        lambda _: SimpleNamespace(stage_input=refuse, close=lambda: closed.append(True)),
    )
    with pytest.raises(ValueError, match="explicit staged"):
        server.DeckCraftMcpServer(workspace=tmp_path, input_paths={"input.pptx": "operator-source"})
    assert closed == [True]


def test_doctor_does_not_initialize_a_session_or_claim_native_readiness(monkeypatch, capsys):
    import json
    from pathlib import Path

    monkeypatch.setattr(cli, "resolve_cli", lambda _: (Path("approved-native-location"), "constructor"))
    monkeypatch.setattr(server, "NativeSession", lambda _: pytest.fail("doctor must not create a native session"))
    assert cli.main(["doctor", "--cli", "approved-native-location"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["native_handshake_verified"] is result["gui_connected"] is False
