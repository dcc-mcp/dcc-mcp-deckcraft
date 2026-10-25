"""Bounded self-contained presentation admission before native open.

This does not rewrite or implement either format. It limits the small reviewed
workflow before the official importer, whose general document limits are much
larger, receives a staged package.
"""

from __future__ import annotations

import io
import json
import math
import os
import re
import stat
import struct
import zipfile
import zlib
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET

MAX_ENTRIES = 1024
MAX_ENTRY = 16 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
MAX_STRUCTURED = 4 * 1024 * 1024
MAX_SLIDES = 32
MIMETYPE = b"application/vnd.storyteller.deckcraft+zip"


def _fail(condition, message):
    if not condition:
        raise ValueError("presentation admission: " + message)


def _xml(data):
    _fail(len(data) <= MAX_STRUCTURED, "structured XML exceeds its bound")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("presentation admission: only UTF-8 XML is reviewed") from exc
    _fail("\0" not in text, "UTF-16/32 XML is outside this candidate")
    encoding = re.search(r"<\?xml[^?]*\bencoding\s*=\s*['\"]([^'\"]+)['\"]", text, re.I)
    _fail(
        encoding is None or encoding.group(1).lower().replace("_", "-") in {"utf-8", "utf8"},
        "only UTF-8 XML is reviewed",
    )
    upper = text.upper()
    _fail(
        "<!DOCTYPE" not in upper and "<!ENTITY" not in upper,
        "bounded XML without a DTD is required",
    )
    try:
        return ET.fromstring(text)
    except (ET.ParseError, RecursionError) as exc:
        raise ValueError("presentation admission: malformed XML") from exc


def validate_png_input(path: Path) -> None:
    """Admit the RGB8/RGBA8 bounded PNG surface without rewriting image bytes."""
    validate_png_bytes(_snapshot(path, 16 * 1024 * 1024))


def _snapshot(path, limit):
    """Read one bounded regular descriptor without following a final link."""
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        before = os.fstat(descriptor)
        _fail(stat.S_ISREG(before.st_mode) and 0 <= before.st_size <= limit, "bounded regular input required")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            data = stream.read(limit + 1)
        after = os.fstat(descriptor)
        _fail(
            len(data) == before.st_size
            and len(data) <= limit
            and (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
            "input changed while reading its snapshot",
        )
        return data
    finally:
        os.close(descriptor)


def validate_png_bytes(data: bytes) -> None:
    """Apply the same picture bounds to direct and package-embedded media."""
    _fail(0 < len(data) <= 16 * 1024 * 1024 and data[:8] == b"\x89PNG\r\n\x1a\n", "bounded PNG required")
    offset, kinds, header = 8, [], None
    while offset < len(data):
        _fail(len(kinds) < 256 and len(data) - offset >= 12, "invalid PNG chunks")
        length = struct.unpack_from(">I", data, offset)[0]
        end = offset + length + 12
        _fail(end <= len(data), "truncated PNG chunk")
        kind, payload = data[offset + 4 : offset + 8], data[offset + 8 : end - 4]
        _fail(all(65 <= value <= 90 or 97 <= value <= 122 for value in kind), "invalid PNG chunk type")
        _fail(zlib.crc32(kind + payload) == struct.unpack_from(">I", data, end - 4)[0], "PNG CRC mismatch")
        _fail(kinds or kind == b"IHDR", "PNG must begin with IHDR")
        if kind == b"IHDR":
            _fail(header is None and length == 13, "invalid PNG IHDR")
            header = struct.unpack(">IIBBBBB", payload)
        kinds.append(kind)
        offset = end
        if kind == b"IEND":
            _fail(length == 0 and offset == len(data), "invalid PNG end")
            break
    _fail(header is not None and kinds[-1:] == [b"IEND"] and b"IDAT" in kinds, "incomplete PNG")
    width, height, depth, color, compression, filtering, interlace = header
    _fail(0 < width <= 2000 and 0 < height <= 2000, "PNG geometry exceeds2000pixels")
    _fail(
        (depth, color, compression, filtering, interlace) in {(8, 2, 0, 0, 0), (8, 6, 0, 0, 0)},
        "only noninterlaced RGB8/RGBA8 PNG is reviewed",
    )
    _fail(
        not {b"acTL", b"fcTL", b"fdAT", b"iCCP"}.intersection(kinds),
        "animated PNG or compressed ICC data requires a separate admission contract",
    )


def validate_presentation_input(path: Path) -> None:
    """Reject oversized/linked inputs without invoking a native process."""
    validate_presentation_bytes(_snapshot(path, MAX_TOTAL), path.suffix.lower())


def validate_presentation_bytes(data: bytes, suffix: str) -> None:
    """Admit the exact snapshot later handed to create-new publication."""
    _fail(0 < len(data) <= MAX_TOTAL, "compressed package exceeds64MiB")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            entries = package.infolist()
            _fail(0 < len(entries) <= MAX_ENTRIES, "ZIP entry count exceeds the reviewed workflow")
            names, total = set(), 0
            for entry in entries:
                name = PurePosixPath(entry.filename)
                _fail(
                    not name.is_absolute()
                    and ".." not in name.parts
                    and "\\" not in entry.filename
                    and ":" not in entry.filename,
                    "unsafe ZIP member path",
                )
                normalized = entry.filename.casefold()
                _fail(normalized not in names, "duplicate ZIP member path")
                names.add(normalized)
                kind = stat.S_IFMT(entry.external_attr >> 16)
                _fail(
                    kind in {0, stat.S_IFREG, stat.S_IFDIR} and not entry.flag_bits & 1,
                    "ZIP links, special files and encryption are outside this workflow",
                )
                _fail(0 <= entry.file_size <= MAX_ENTRY, "one inflated ZIP entry exceeds16MiB")
                total += entry.file_size
                _fail(total <= MAX_TOTAL, "inflated ZIP total exceeds64MiB")
            inflated = 0
            for entry in entries:
                if entry.is_dir():
                    continue
                count = 0
                with package.open(entry) as stream:
                    while chunk := stream.read(min(1024 * 1024, MAX_ENTRY - count + 1)):
                        count += len(chunk)
                        inflated += len(chunk)
                        _fail(
                            count <= MAX_ENTRY and inflated <= MAX_TOTAL, "actual inflated ZIP bytes exceed the bound"
                        )
                _fail(count == entry.file_size, "inflated ZIP member differs from its declared size")
            if suffix.lower() == ".deckcraft":
                _native(package)
            elif suffix.lower() == ".pptx":
                _pptx(package)
            else:
                raise ValueError("presentation admission: only native DeckCraft or PPTX is reviewed")
    except (zipfile.BadZipFile, OSError, KeyError, RuntimeError) as exc:
        raise ValueError("presentation admission: unreadable presentation package") from exc


def validate_output_bytes(name: str, data: bytes) -> None:
    suffix = Path(name).suffix.lower()
    if suffix in {".deckcraft", ".pptx"}:
        validate_presentation_bytes(data, suffix)
    elif suffix == ".png":
        validate_png_bytes(data)
    elif suffix == ".pdf":
        # Container/signature admission only. The independent native case uses
        # a PDF reader and genuine PdfCraft consumption for semantic readback.
        _fail(0 < len(data) <= MAX_TOTAL, "bounded PDF output required")
        _fail(data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF"), "complete PDF envelope required")
    else:
        raise ValueError("presentation admission: output format outside reviewed workflow")


def _read(package, name, limit=MAX_STRUCTURED):
    info = package.getinfo(name)
    _fail(info.file_size <= limit, "presentation part exceeds its bound")
    with package.open(info) as source:
        data = source.read(limit + 1)
    _fail(len(data) == info.file_size and len(data) <= limit, "inflated part differs from its bound")
    return data


def _native(package):
    _fail(_read(package, "mimetype") == MIMETYPE, "unexpected native mimetype")
    try:
        manifest = json.loads(_read(package, "presentation.json"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("presentation admission: malformed native manifest") from exc
    _fail(isinstance(manifest, dict) and manifest.get("format") == "deckcraft", "native manifest format required")
    presentation = manifest.get("presentation")
    _fail(isinstance(presentation, dict), "native presentation object required")
    slides = presentation.get("slides")
    _fail(isinstance(slides, list) and len(slides) <= MAX_SLIDES, "native slide count exceeds32")
    geometry = presentation.get("slideSize", {})
    _fail(isinstance(geometry, dict), "native slideSize required")
    for key in ("width", "height"):
        value = geometry.get(key)
        _fail(
            not isinstance(value, bool)
            and isinstance(value, (int, float))
            and math.isfinite(value)
            and 0 < value <= 4096,
            "native slide dimensions exceed4096points",
        )
    media = presentation.get("media", [])
    _fail(isinstance(media, list) and len(media) <= 128, "native media count exceeds128")
    for item in media:
        _fail(
            isinstance(item, dict) and item.get("link") is None,
            "external or linked native media is outside this workflow",
        )
        identifier = item.get("id")
        _fail(type(identifier) is int and 0 <= identifier < 2**32, "native media id is invalid")
        _fail(item.get("contentType") == "image/png", "only embedded PNG media is reviewed")
        validate_png_bytes(_read(package, "media/" + str(identifier), MAX_ENTRY))


def _pptx(package):
    required = {"[Content_Types].xml", "_rels/.rels", "ppt/presentation.xml"}
    _fail(required.issubset(package.namelist()), "required OOXML parts are missing")
    root = _xml(_read(package, "ppt/presentation.xml"))
    slides = root.findall(
        "{http://schemas.openxmlformats.org/presentationml/2006/main}sldIdLst/{http://schemas.openxmlformats.org/presentationml/2006/main}sldId"
    )
    _fail(len(slides) <= MAX_SLIDES, "PPTX slide count exceeds32")
    geometry = root.find("{http://schemas.openxmlformats.org/presentationml/2006/main}sldSz")
    _fail(geometry is not None, "PPTX slide geometry is missing")
    try:
        dimensions = [int(geometry.attrib[key]) for key in ("cx", "cy")]
    except (KeyError, ValueError) as exc:
        raise ValueError("presentation admission: malformed PPTX dimensions") from exc
    _fail(all(0 < value <= 4096 * 12700 for value in dimensions), "PPTX slide dimensions exceed4096points")
    for info in package.infolist():
        lowered = info.filename.lower()
        _fail(
            not ("vbaproject" in lowered or "activex" in lowered or lowered.startswith("ppt/embeddings/")),
            "macro and embedded application content is outside this workflow",
        )
        if lowered.startswith("ppt/media/") and not info.is_dir():
            _fail(lowered.endswith(".png"), "only embedded PPTX PNG media is reviewed")
            validate_png_bytes(_read(package, info.filename, MAX_ENTRY))
        if lowered.endswith(".rels"):
            relationships = _xml(_read(package, info.filename))
            for relationship in relationships:
                _fail(
                    relationship.attrib.get("TargetMode", "").lower() != "external",
                    "external OOXML relationship is outside this workflow",
                )
                target = relationship.attrib.get("Target", "")
                _fail(
                    ":" not in target and "\\" not in target and not target.startswith("//"),
                    "OOXML relationship is not a self-contained package target",
                )
