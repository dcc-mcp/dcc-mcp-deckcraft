"""Independent ZIP/JSON/OOXML/PDF/pixel checks for the original DeckCraft case."""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import PurePosixPath

TITLE = "DCC-MCP native asset handoff"
SOURCE_SHA256 = "a3c7da85594ac1b08d0b2b7a94fa882e1c69a18e58d2d59cd8d332441dab2d25"
SLIDE_WIDTH, SLIDE_HEIGHT = 960, 540
NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bounded_zip(path):
    require(path.stat().st_size <= 32 * 1024 * 1024, "case package exceeds32MiB")
    archive = zipfile.ZipFile(path)
    try:
        members = archive.infolist()
        names = [member.filename for member in members]
        require(0 < len(members) <= 512 and len(names) == len(set(names)), "invalid ZIP member list")
        require(sum(member.file_size for member in members) <= 32 * 1024 * 1024, "case ZIP inflation exceeds32MiB")
        for member in members:
            name = PurePosixPath(member.filename)
            require(
                not name.is_absolute() and ".." not in name.parts and "\\" not in member.orig_filename,
                "unsafe ZIP path",
            )
            require(member.file_size <= 8 * 1024 * 1024 and not member.flag_bits & 1, "large/encrypted ZIP member")
        return archive
    except BaseException:
        archive.close()
        raise


def xml(data):
    require(len(data) <= 8 * 1024 * 1024, "XML member exceeds case bounds")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("case requires UTF-8 XML") from exc
    require("\0" not in text, "case does not accept UTF-16/32 XML")
    encoding = re.search(r"<\?xml[^?]*\bencoding\s*=\s*['\"]([^'\"]+)['\"]", text, re.I)
    require(
        encoding is None or encoding.group(1).lower().replace("_", "-") in {"utf-8", "utf8"}, "case requires UTF-8 XML"
    )
    require(
        "<!DOCTYPE" not in text.upper() and "<!ENTITY" not in text.upper(),
        "external XML declarations are outside case",
    )
    return ET.fromstring(text)


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def inspect_native(path):
    with bounded_zip(path) as archive:
        require(archive.read("mimetype") == b"application/vnd.storyteller.deckcraft+zip", "native package MIME differs")
        manifest = json.loads(archive.read("presentation.json"))
        require(
            manifest["format"] == "deckcraft" and type(manifest["version"]) is int and manifest["version"] == 1,
            "native format contract differs",
        )
        presentation = manifest["presentation"]
        require(
            presentation["slideSize"] == {"width": SLIDE_WIDTH, "height": SLIDE_HEIGHT}, "native slide size differs"
        )
        require(
            isinstance(presentation["slides"], list) and len(presentation["slides"]) == 1,
            "case must contain exactly one native slide",
        )
        shapes = presentation["slides"][0]["shapes"]
        require(len(shapes) == 3, "case must retain exactly three authored shapes")
        require(
            TITLE in "".join(text for shape in shapes for text in strings(shape.get("text"))), "native shape text lost"
        )
        pictures = [shape for shape in shapes if shape["kind"]["type"] == "picture"]
        require(len(pictures) == 1, "case must retain one native picture shape")
        media_id = pictures[0]["kind"]["fill"]["media"]
        embedded = archive.read(f"media/{media_id}")
        require(digest(embedded) == SOURCE_SHA256, "native embedded PNG bytes differ from producer")
        media = [row for row in presentation["media"] if row["id"] == media_id]
        require(
            len(media) == 1 and media[0]["contentType"] == "image/png" and not media[0].get("link"),
            "native PNG must be embedded, not linked",
        )
        return {
            "format": "deckcraft",
            "version": manifest["version"],
            "generator": manifest["generator"],
            "slide_count": 1,
            "slide_size_points": [SLIDE_WIDTH, SLIDE_HEIGHT],
            "shape_count": len(shapes),
            "embedded_png_sha256": digest(embedded),
            "title": TITLE,
            "media_id": media_id,
        }


def _relationships(archive, owner):
    folder, basename = posixpath.split(owner)
    relname = posixpath.join(folder, "_rels", basename + ".rels")
    root = xml(archive.read(relname))
    rows = {}
    for row in root:
        require(row.get("TargetMode", "Internal") != "External", "case must not contain external OPC relationships")
        target = row.attrib["Target"]
        require(":" not in target and "?" not in target and "#" not in target, "non-package OPC target")
        part = (
            posixpath.normpath(target.lstrip("/"))
            if target.startswith("/")
            else posixpath.normpath(posixpath.join(folder, target))
        )
        require(
            not part.startswith("../") and part in archive.namelist(),
            "OPC relationship does not resolve inside package",
        )
        require(row.attrib["Id"] not in rows, "duplicate OPC relationship id")
        rows[row.attrib["Id"]] = {"part": part, "type": row.attrib["Type"]}
    return rows


def inspect_pptx(path):
    with bounded_zip(path) as archive:
        presentation = xml(archive.read("ppt/presentation.xml"))
        size = presentation.find("p:sldSz", NS)
        require(
            size is not None
            and int(size.attrib["cx"]) == SLIDE_WIDTH * 12700
            and int(size.attrib["cy"]) == SLIDE_HEIGHT * 12700,
            "OOXML slide size differs",
        )
        slides = presentation.findall("p:sldIdLst/p:sldId", NS)
        require(len(slides) == 1, "OOXML must list exactly one slide")
        rels = _relationships(archive, "ppt/presentation.xml")
        slide_part = rels[slides[0].attrib["{" + NS["r"] + "}id"]]["part"]
        slide = xml(archive.read(slide_part))
        require(TITLE in "".join(node.text or "" for node in slide.findall(".//a:t", NS)), "OOXML title lost")
        pictures = slide.findall(".//p:pic", NS)
        require(len(pictures) == 1, "OOXML must retain one picture")
        blip = pictures[0].find("p:blipFill/a:blip", NS)
        require(blip is not None, "OOXML picture has no blip")
        image_rel = blip.attrib["{" + NS["r"] + "}embed"]
        slide_rels = _relationships(archive, slide_part)
        image_part = slide_rels[image_rel]["part"]
        require(slide_rels[image_rel]["type"].endswith("/image"), "picture relationship is not image")
        require(digest(archive.read(image_part)) == SOURCE_SHA256, "PPTX embedded PNG bytes differ from producer")
        transform = pictures[0].find("p:spPr/a:xfrm", NS)
        require(transform is not None, "OOXML picture transform missing")
        offset, extent = transform.find("a:off", NS), transform.find("a:ext", NS)
        require(offset is not None and extent is not None, "OOXML picture geometry missing")
        require(
            [int(offset.get("x")), int(offset.get("y")), int(extent.get("cx")), int(extent.get("cy"))]
            == [64 * 12700, 180 * 12700, 320 * 12700, 200 * 12700],
            "OOXML picture geometry differs",
        )
        return {
            "slide_count": 1,
            "slide_part": slide_part,
            "slide_size_points": [SLIDE_WIDTH, SLIDE_HEIGHT],
            "embedded_png_part": image_part,
            "embedded_png_sha256": SOURCE_SHA256,
            "picture_rect_points": [64, 180, 320, 200],
            "title": TITLE,
            "full_powerpoint_compatibility_verified": False,
        }


def inspect_png(path):
    from PIL import Image

    with Image.open(path) as image:
        require(image.format == "PNG" and image.size == (SLIDE_WIDTH, SLIDE_HEIGHT), "rendered slide PNG size differs")
        require(image.mode in {"RGB", "RGBA"}, "case requires RGB/RGBA render")
        rgba = image.convert("RGBA")
        samples = {
            "source_background": ((72, 188), (36, 120, 229, 255)),
            "source_star": ((224, 280), (255, 178, 28, 255)),
            "source_line": ((144, 350), (255, 255, 255, 255)),
            "original_accent": ((80, 474), (36, 120, 229, 255)),
        }
        actual = {}
        for label, (point, expected) in samples.items():
            pixel = rgba.getpixel(point)
            require(
                max(abs(a - b) for a, b in zip(pixel, expected, strict=True)) <= 2,
                "PNG interior sample differs: " + label,
            )
            actual[label] = list(pixel)
        require(rgba.getextrema()[3] == (255, 255), "slide must have opaque background")
        return {
            "size": list(image.size),
            "mode": image.mode,
            "metadata_keys": sorted(image.info),
            "decoded_rgb_sha256": digest(image.convert("RGB").tobytes()),
            "interior_samples": actual,
            "maximum_sample_channel_error": 2,
            "typography_pixel_identity_verified": False,
            "icc_ocio_transform_verified": False,
        }


def inspect_pdf(path):
    from pypdf import PdfReader

    require(path.stat().st_size <= 32 * 1024 * 1024, "PDF case exceeds32MiB")
    reader = PdfReader(path)
    require(not reader.is_encrypted and len(reader.pages) == 1, "PDF must be one unencrypted page")
    page = reader.pages[0]
    require([float(value) for value in page.mediabox] == [0, 0, SLIDE_WIDTH, SLIDE_HEIGHT], "PDF MediaBox differs")
    require(int(page.get("/Rotate", 0)) % 360 == 0, "PDF page is unexpectedly rotated")
    extracted = " ".join((page.extract_text() or "").split())
    require(TITLE in extracted, "PDF searchable original title lost")
    return {
        "pages": 1,
        "media_box_points": [0, 0, SLIDE_WIDTH, SLIDE_HEIGHT],
        "searchable_title": TITLE,
        "font_pixel_identity_verified": False,
        "pdfa_pdfx_or_print_color_verified": False,
    }
