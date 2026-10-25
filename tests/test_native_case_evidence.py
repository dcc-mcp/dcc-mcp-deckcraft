"""Fault injection preserves native proof diagnostics without starting a host."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from scripts import native_acceptance as case
from scripts.deckcraft_case_client import McpClient


def native_result(payload=None, *, ok=True, text=None):
    return {
        "ok": ok,
        "outcome": "completed",
        "native": {
            "isError": not ok,
            "content": [{"type": "text", "text": text if text is not None else json.dumps(payload)}],
        },
    }


@pytest.fixture
def inject(monkeypatch):
    import dcc_mcp_deckcraft

    def configure(*, result=None, call_error=None, stop_error=None, preview_error=None):
        instances = []

        class Server:
            def __init__(self, **kwargs):
                self.native = SimpleNamespace(state="new", server_info={"name": "deckcraft"})
                self.input_receipts = []
                self.stops = 0
                instances.append(self)

            def start(self, **kwargs):
                self.native.state = "ready"
                return SimpleNamespace(port=None, mcp_url=lambda: "http://unused-proof.invalid/mcp")

            def stop(self):
                self.stops += 1
                if stop_error:
                    raise stop_error
                self.native.state = "closed"

        class Client:
            def __init__(self, url):
                self.counter = 0

            def call(self, name, arguments):
                self.counter += 1
                if name == "native_tools":
                    return {"result": {"tools": [{"name": "inspect_document"}]}}
                if call_error:
                    raise call_error
                return {"result": result}

        monkeypatch.setattr(dcc_mcp_deckcraft, "DeckCraftMcpServer", Server)
        # The sibling adapter is source-installed only in native CI. Failure
        # receipt unit tests must not depend on its presence in this machine.
        pdf_module = ModuleType("dcc_mcp_pdfcraft")
        pdf_module.PdfCraftMcpServer = Server
        monkeypatch.setitem(sys.modules, "dcc_mcp_pdfcraft", pdf_module)
        monkeypatch.setattr(case, "McpClient", Client)
        monkeypatch.setattr(case, "initialize", lambda *_: lambda suffix: suffix)
        if preview_error:
            monkeypatch.setattr(case, "inspect_png", lambda _: (_ for _ in ()).throw(preview_error))
        return instances

    return configure


@pytest.mark.parametrize("fault", ["native_error", "invalid_json", "readback_geometry"])
def test_phase_retains_raw_result_before_native_or_oracle_assertion(inject, tmp_path, fault):
    if fault == "native_error":
        result = native_result(ok=False, text="complete native failure diagnostics")
    elif fault == "invalid_json":
        result = native_result(text="not JSON: diagnostic payload")
    else:
        result = native_result({"slides": []})
    instances = inject(result=result)
    report = {"checks": [], "phases": []}
    with pytest.raises(ValueError):
        case.phase(
            SimpleNamespace(deckcraft_cli=Path("unused")), tmp_path / "phase", {}, [("inspect_document", {})], report
        )
    phase = report["phases"][0]
    attempt = phase["steps"][0]
    assert not phase["passed"] and "error" in phase and "error" in attempt
    assert attempt["mcp_result"] == {"result": result} and attempt["result"] == result
    assert instances[0].stops == 1


def test_phase_keeps_primary_mcp_response_when_cleanup_also_fails(inject, tmp_path):
    response = {"isError": True, "content": [{"type": "text", "text": "native detail " * 500}]}
    original = RuntimeError(response)
    instances = inject(call_error=original, stop_error=OSError("cleanup failed"))
    report = {"checks": [], "phases": []}
    with pytest.raises(RuntimeError) as caught:
        case.phase(
            SimpleNamespace(deckcraft_cli=Path("unused")), tmp_path / "phase", {}, [("inspect_document", {})], report
        )
    assert caught.value is original
    phase = report["phases"][0]
    assert phase["steps"][0]["error"]["mcp_response"] == response
    assert phase["error"]["mcp_response"] == response
    assert phase["cleanup_error"]["type"] == "OSError" and report["cleanup_errors"] == [phase["cleanup_error"]]
    assert instances[0].stops == 1


def test_cleanup_failure_without_primary_error_is_still_fatal(inject, tmp_path):
    inject(result=native_result({"slides": [{}]}), stop_error=OSError("cleanup failed"))
    report = {"checks": [], "phases": []}
    with pytest.raises(OSError, match="cleanup failed"):
        case.phase(
            SimpleNamespace(deckcraft_cli=Path("unused")), tmp_path / "phase", {}, [("inspect_document", {})], report
        )
    assert not report["phases"][0]["passed"]
    assert report["phases"][0]["cleanup_error"]["type"] == "OSError"


@pytest.mark.parametrize("fault", ["partial_batch", "mcp_error"])
def test_pdf_consumer_preserves_failed_attempt_and_primary_error(inject, tmp_path, fault):
    response = {"isError": True, "content": [{"type": "text", "text": "full PDF failure payload"}]}
    result = {"steps": [{"opened": 1}], "outputs": [], "diagnostics": "partial native result"}
    inject(
        result=result,
        call_error=RuntimeError(response) if fault == "mcp_error" else None,
        stop_error=OSError("PDF cleanup failed"),
    )
    pdf = tmp_path / "source.pdf"
    pdf.write_bytes(b"%PDF-1.7\nfixture not parsed by this failure test")
    report = {"checks": []}
    args = SimpleNamespace(output=tmp_path, pdfcraft_cli=Path("unused"))
    with pytest.raises((ValueError, RuntimeError)):
        case.consume_pdf(args, pdf, report)
    consumer = report["pdfcraft_consumer"]
    assert not consumer["completed"] and "error" in consumer
    assert len(consumer["attempts"][0]["arguments"]["steps"]) == 4
    if fault == "mcp_error":
        assert consumer["attempts"][0]["error"]["mcp_response"] == response
    else:
        assert consumer["attempts"][0]["mcp_result"] == {"result": result} and consumer["result"] == result
    assert consumer["cleanup_error"]["type"] == "OSError"


def test_jsonrpc_client_error_keeps_full_response_object(monkeypatch):
    response = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "data": {"diagnostic": "x" * 4000}}}

    class Reply:
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self, _):
            return json.dumps(response).encode()

    monkeypatch.setattr("scripts.deckcraft_case_client.urllib.request.urlopen", lambda *_args, **_kwargs: Reply())
    with pytest.raises(RuntimeError) as caught:
        McpClient("http://unused.invalid/mcp").request("tools/call", {})
    assert case.exception_receipt(caught.value)["mcp_response"] == response


def test_main_writes_false_report_with_runtime_hash_and_full_primary_response(monkeypatch, tmp_path):
    cli = tmp_path / "not-executed-cli"
    cli.write_bytes(b"only a fault-injection fixture")
    cli_sha = hashlib.sha256(cli.read_bytes()).hexdigest()
    provenance = tmp_path / "provenance.json"
    provenance.write_text(
        json.dumps(
            {
                "repository": "storytold/deckcraft",
                "tag": case.SOURCE_TAG,
                "source_commit": case.SOURCE_COMMIT,
                "cli_sha256": cli_sha,
            }
        )
    )
    response = {"isError": True, "content": [{"type": "text", "text": "full original response"}]}
    monkeypatch.setattr(case.platform, "system", lambda: "Linux")
    monkeypatch.setattr(case.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(case, "validate_runtime_provenance", lambda *_: None)
    monkeypatch.setattr(case, "version", lambda _: "fixture")
    monkeypatch.setattr(
        case.subprocess,
        "check_output",
        lambda command, **_kwargs: case.PDF_SOURCE_COMMIT if command[0] == "git" else "not executed",
    )
    monkeypatch.setattr(case, "PDF_CLI_SHA256", cli_sha)
    monkeypatch.setattr(case, "sync_source", lambda *_: tmp_path / "unused.png")

    def fail_phase(*_):
        raise RuntimeError(response)

    monkeypatch.setattr(case, "phase", fail_phase)
    output = tmp_path / "output"
    with pytest.raises(RuntimeError):
        case.main(
            [
                "--deckcraft-cli",
                str(cli),
                "--output",
                str(output),
                "--runtime-provenance",
                str(provenance),
                "--pdfcraft-cli",
                str(cli),
                "--pdfcraft-source",
                str(tmp_path),
                "--adapter-source-commit",
                "a" * 40,
            ]
        )
    receipt = json.loads((output / "deckcraft-native-report.json").read_text())
    assert receipt["passed"] is False and receipt["runtime_cli_sha256"] == cli_sha
    assert receipt["runtime_provenance"]["cli_sha256"] == cli_sha
    assert receipt["error"]["mcp_response"] == response


def test_main_refuses_missing_adapter_source_commit_before_any_vendor_execution(monkeypatch, tmp_path):
    cli = tmp_path / "inert-never-executed"
    cli.write_bytes(b"fixture")
    provenance = tmp_path / "provenance.json"
    provenance.write_text("{}")
    monkeypatch.delenv("DCC_MCP_QUALIFICATION_SOURCE_COMMIT", raising=False)
    monkeypatch.setattr(case.platform, "system", lambda: "Linux")
    monkeypatch.setattr(case.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(case, "validate_runtime_provenance", lambda *_: None)
    monkeypatch.setattr(case, "version", lambda _: "fixture")
    calls = []
    monkeypatch.setattr(case.subprocess, "check_output", lambda *a, **k: calls.append(a))
    output = tmp_path / "failed-proof"
    with pytest.raises(ValueError, match="source commit required"):
        case.main(
            [
                "--deckcraft-cli",
                str(cli),
                "--output",
                str(output),
                "--deckcraft-provenance",
                str(provenance),
                "--pdfcraft-cli",
                str(cli),
                "--pdfcraft-source",
                str(tmp_path),
            ]
        )
    report = json.loads((output / "deckcraft-native-report.json").read_text())
    assert report["passed"] is False
    assert report["case_source"]["repository"] == "dcc-mcp/dcc-mcp-deckcraft"
    assert report["case_source"]["source_commit"] is None
    assert not calls
