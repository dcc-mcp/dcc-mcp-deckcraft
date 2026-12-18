"""An explicit synthetic peer for protocol tests, never vendor qualification."""

import json
import sys
from pathlib import Path

calls = 0
schemas = {
    "inspect_document": {},
    "inspect_slide": {"index": {"type": "integer"}},
    "new_presentation": {"blank": {"type": "boolean"}, "theme": {"type": "string"}},
    "add_slide": {"layout": {"type": "string"}, "title": {"type": "string"}, "body": {"type": "string"}},
    "go_to_slide": {"index": {"type": "integer"}},
    "add_shape": {key: {} for key in ("preset", "x", "y", "w", "h", "fill", "line", "text")},
    "add_text_box": {key: {} for key in ("x", "y", "w", "h", "text", "size", "color", "align")},
    "insert_picture": {key: {} for key in ("path", "name", "x", "y", "w", "h")},
    "open_presentation": {"path": {"type": "string"}},
    "save_presentation": {"path": {"type": "string"}},
    "export": {key: {} for key in ("path", "format", "slide", "all", "scale", "layout", "dpi", "textLayer", "slides")},
    "run_command": {"command": {"type": "string"}},
}
for line in sys.stdin:
    request = json.loads(line)
    if "id" not in request:
        continue
    method, params = request["method"], request.get("params", {})
    if method == "initialize":
        result = {
            "protocolVersion": params["protocolVersion"],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "deckcraft", "version": "fixture"},
        }
    elif method == "tools/list":
        result = {
            "tools": [
                {
                    "name": name,
                    "description": "synthetic Deck peer",
                    "inputSchema": {"type": "object", "properties": props, "additionalProperties": False},
                }
                for name, props in schemas.items()
            ]
        }
    elif method == "tools/call":
        calls += 1
        name, arguments = params["name"], params.get("arguments", {})
        value = {"calls": calls, "tool": name}
        if name == "inspect_document":
            value["slides"] = [{"index": 0, "title": "synthetic owned deck"}]
        if name in {"save_presentation", "export"}:
            Path(arguments["path"]).write_bytes(b"synthetic-deck-test-artifact")
        result = {"content": [{"type": "text", "text": json.dumps(value)}], "isError": False}
    else:
        result = {}
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
