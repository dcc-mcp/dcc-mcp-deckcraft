"""DeckCraft policy over the shared official MCP SDK session and owned workspace."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from threading import RLock

from dcc_mcp_deckcraft.sdk import ManagedMcpSession, NativeOutcomeUnknown, StdioMcpConfig
from dcc_mcp_deckcraft.workspace import Workspace

from .admission import validate_output_bytes, validate_png_bytes, validate_presentation_bytes
from .host import resolve_cli
from .policy import REVIEWED_TOOLS, prepare_call


@dataclass(frozen=True)
class SessionConfig:
    cli: Path | str | None
    workspace: Path | str
    timeout: float = 30


class NativeSession:
    def __init__(self, config: SessionConfig):
        self.config = config
        self._operation_lock = RLock()
        self.binary, self.binary_source = resolve_cli(config.cli)
        if self.binary is None:
            raise FileNotFoundError("DeckCraft CLI not found; configure DECKCRAFT_CLI or cli explicitly")
        self.workspace = Workspace(Path(config.workspace))
        # DeckCraft defaults to its own headless engine. Explicit roots reject
        # --connect upstream; no live app, sample deck, or fallback is selected.
        self.session = ManagedMcpSession(
            StdioMcpConfig(
                product="deckcraft",
                binary=self.binary,
                args=[
                    "mcp",
                    "--automation-read-root",
                    str(self.workspace.private),
                    "--automation-write-root",
                    str(self.workspace.private),
                ],
                cwd=self.workspace.private,
                timeout=config.timeout,
            )
        )

    @property
    def state(self):
        return self.session.state

    @property
    def server_info(self):
        return self.session.server_info

    def list_tools(self):
        with self._operation_lock:
            return [dict(tool, adapter_callable=tool["name"] in REVIEWED_TOOLS) for tool in self.session.list_tools()]

    def describe_tool(self, name):
        with self._operation_lock:
            return dict(self.session.describe_tool(name), adapter_callable=name in REVIEWED_TOOLS)

    def stage_input(self, source, name=None):
        with self._operation_lock:
            if self.state not in {"new", "ready"}:
                raise RuntimeError("cannot stage input in a closed or indeterminate session")
            selected = name if name is not None else Path(source).name
            suffix = Path(selected).suffix.lower()
            if suffix not in {".png", ".deckcraft", ".pptx"}:
                raise ValueError("DeckCraft stages only PNG, .deckcraft or PPTX inputs")
            receipt = self.workspace.stage(Path(source), selected)
            try:
                snapshot = self.workspace.read_private(selected)
                if suffix == ".png":
                    validate_png_bytes(snapshot)
                else:
                    validate_presentation_bytes(snapshot, suffix)
            except BaseException:
                # The staged copy is ours (O_EXCL) and failed admission; do not
                # leave it behind to block a corrected re-upload of the same name.
                self.workspace.discard_private(selected)
                raise
            return receipt

    def call(self, name, arguments=None):
        # Serialize the product operation through publication, not only its
        # wire request; concurrent saves must not overwrite private bytes
        # before the first caller's receipt is published.
        with self._operation_lock:
            return self._call(name, arguments)

    def _call(self, name, arguments=None):
        args, output = prepare_call(name, arguments if arguments is not None else {}, self.workspace)
        native = self.session.call(name, args)
        result = {"ok": not native.get("isError", False), "outcome": "completed", "native": native}
        if output is not None and result["ok"]:
            try:
                snapshot = self.workspace.read_private(output)
                validate_output_bytes(output, snapshot)
                result["published"] = self.workspace.publish_snapshot(output, snapshot)
            except BaseException as exc:
                self.session.invalidate("native write completed but publication failed")
                error = NativeOutcomeUnknown(
                    "native write completed but publication failed; preserve and inspect artifacts"
                )
                error.native_result = native
                raise error from exc
        return result

    def close(self):
        with self._operation_lock:
            self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
