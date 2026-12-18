"""Reviewed presentation operations; upstream's live schema remains authoritative."""

from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path

from dcc_mcp_deckcraft.workspace import logical_name, require_publication_support

from .admission import validate_png_input, validate_presentation_input

REVIEWED_TOOLS = frozenset(
    {
        "new_presentation",
        "open_presentation",
        "save_presentation",
        "export",
        "inspect_document",
        "inspect_slide",
        "add_slide",
        "go_to_slide",
        "add_shape",
        "add_text_box",
        "insert_picture",
    }
)
READ_ONLY_TOOLS = frozenset({"inspect_document", "inspect_slide"})
MAX_JSON_BYTES = 1024 * 1024
MAX_TEXT = 8192
_COLOR = re.compile(r"#[0-9a-fA-F]{6}\Z")
_FIELDS = {
    "inspect_document": set(),
    "inspect_slide": {"index"},
    "new_presentation": {"theme", "blank"},
    "add_slide": {"layout", "title", "body"},
    "go_to_slide": {"index"},
    "open_presentation": {"path"},
    "save_presentation": {"path"},
    "add_shape": {"preset", "x", "y", "w", "h", "text", "fill", "line"},
    "add_text_box": {"x", "y", "w", "h", "text", "size", "color", "align"},
    "insert_picture": {"path", "name", "x", "y", "w", "h"},
}


def _number(value, *, minimum, maximum, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(label + " must be a finite number")
    if not minimum <= value <= maximum:
        raise ValueError(label + " is outside this bounded presentation workflow")


def _index(value):
    if type(value) is not int or not 0 <= value < 128:
        raise ValueError("slide index must be an integer from0 through127")


def _text_fields(args):
    for field in ("text", "title", "body", "name"):
        if field in args and (not isinstance(args[field], str) or len(args[field]) > MAX_TEXT):
            raise ValueError(field + " must be a bounded plain string")


def prepare_call(name: str, arguments: dict, workspace) -> tuple[dict, str | None]:
    """Rewrite only staged reads and new owned outputs; never forward generic commands."""
    if name not in REVIEWED_TOOLS:
        raise ValueError("tool is outside this adapter's reviewed presentation workflow")
    if not isinstance(arguments, dict) or len(json.dumps(arguments, allow_nan=False).encode()) > MAX_JSON_BYTES:
        raise ValueError("arguments must be a JSON object of at most1MiB")
    args = copy.deepcopy(arguments)
    if name in _FIELDS and set(args) - _FIELDS[name]:
        raise ValueError("arguments are outside the reviewed operation fields")
    if name not in READ_ONLY_TOOLS:
        require_publication_support()
    _text_fields(args)
    published = None
    if name in {"open_presentation", "save_presentation", "export", "insert_picture"}:
        filename = logical_name(args.get("path"))
        path = workspace.path(filename)
        if name in {"open_presentation", "insert_picture"}:
            if path.is_symlink() or not path.is_file():
                raise ValueError("file reads require an explicitly staged plain input")
            if name == "open_presentation":
                if set(args) != {"path"} or Path(filename).suffix.lower() not in {".deckcraft", ".pptx"}:
                    raise ValueError("open_presentation accepts only a staged .deckcraft or .pptx path")
                validate_presentation_input(path)
            else:
                if set(args) - {"path", "name", "x", "y", "w", "h"} or Path(filename).suffix.lower() != ".png":
                    raise ValueError(
                        "insert_picture accepts only a staged PNG and bounded geometry; inline data is disabled"
                    )
                validate_png_input(path)
        else:
            if (
                path.exists()
                or path.is_symlink()
                or (workspace.root / filename).exists()
                or (workspace.root / filename).is_symlink()
            ):
                raise FileExistsError("presentation outputs never overwrite an existing artifact")
            if name == "save_presentation":
                if set(args) != {"path"} or Path(filename).suffix.lower() not in {".deckcraft", ".pptx"}:
                    raise ValueError("save_presentation accepts only a new .deckcraft or .pptx path")
            else:
                _export(args, filename)
            published = filename
        args["path"] = str(path)
    if name in {"add_shape", "add_text_box", "insert_picture"}:
        for field in ("x", "y"):
            if field in args:
                _number(args[field], minimum=-8192, maximum=8192, label=field)
        for field in ("w", "h"):
            if field in args:
                _number(args[field], minimum=0.01, maximum=4096, label=field)
        if "size" in args:
            _number(args["size"], minimum=6, maximum=96, label="font size")
        for field in ("fill", "line", "color"):
            if field in args and (
                not isinstance(args[field], str)
                or not (_COLOR.fullmatch(args[field]) or field == "line" and args[field] == "none")
            ):
                raise ValueError(field + " must be a reviewed RGB hex color (or line:none)")
    if name == "add_shape" and args.get("preset") not in {"rect", "roundRect", "ellipse", "star5", "line"}:
        raise ValueError("shape preset is outside the reviewed original geometry subset")
    if name == "add_text_box" and args.get("align", "left") not in {"left", "center", "right", "justify"}:
        raise ValueError("text alignment is outside the reviewed presentation surface")
    if name == "new_presentation":
        if set(args) - {"theme", "blank"} or args.get("theme", "DeckCraft") != "DeckCraft":
            raise ValueError("new_presentation currently uses the original DeckCraft theme only")
        if "blank" in args and type(args["blank"]) is not bool:
            raise ValueError("blank must be a boolean")
    if name == "add_slide":
        if set(args) - {"layout", "title", "body"} or args.get("layout", "blank") not in {"blank", "titleOnly"}:
            raise ValueError("this candidate adds only blank or titleOnly slides with original text")
        args.setdefault("layout", "blank")
    if name in {"go_to_slide", "inspect_slide"} and "index" in args:
        _index(args["index"])
    return args, published


def _export(args, filename):
    format_name = args.get("format", Path(filename).suffix[1:])
    if format_name not in {"png", "pdf"} or Path(filename).suffix.lower() != "." + format_name:
        raise ValueError("export requires a new matching PNG or PDF path")
    allowed = (
        {"path", "format", "slide", "scale", "all"}
        if format_name == "png"
        else {"path", "format", "slides", "layout", "dpi", "textLayer"}
    )
    if set(args) - allowed:
        raise ValueError("export options are outside the reviewed single-slide surface")
    args["format"] = format_name
    if format_name == "png":
        if args.get("all", False) is not False:
            raise ValueError("multi-file image export is not supported by this publication contract")
        _index(args.get("slide", 0))
        _number(args.get("scale", 1), minimum=0.1, maximum=2, label="PNG scale")
        args.setdefault("scale", 1)
        args.setdefault("slide", 0)
        args.setdefault("all", False)
    else:
        if args.get("layout", "slides") != "slides":
            raise ValueError("only the original single-slide PDF layout is qualified")
        slides = args.get("slides", [0])
        if not isinstance(slides, list) or len(slides) != 1:
            raise ValueError("PDF export requires exactly one selected slide")
        _index(slides[0])
        _number(args.get("dpi", 72), minimum=36, maximum=144, label="PDF dpi")
        if "textLayer" in args and type(args["textLayer"]) is not bool:
            raise ValueError("textLayer must be boolean")
        args.setdefault("dpi", 72)
        args.setdefault("slides", [0])
        args.setdefault("layout", "slides")
        args.setdefault("textLayer", True)
