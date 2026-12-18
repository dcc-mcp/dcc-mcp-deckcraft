import json
import os
import stat
import struct
import sys
import warnings
import zipfile
import zlib

import pytest

from dcc_mcp_deckcraft import NativeSession, SessionConfig, admission, policy


def native_parts(*, linked=False, width=960, slides=1):
    manifest = {
        "format": "deckcraft",
        "version": 1,
        "presentation": {
            "slideSize": {"width": width, "height": 540},
            "slides": [{} for _ in range(slides)],
            "media": [{"id": 1, "link": "file:///outside/image.png"}] if linked else [],
        },
    }
    return [("mimetype", admission.MIMETYPE), ("presentation.json", json.dumps(manifest).encode())]


def pptx_parts(*, external=False, target="slides/slide1.xml", width=12192000):
    return [
        ("[Content_Types].xml", b"<Types/>"),
        ("_rels/.rels", b"<Relationships/>"),
        (
            "ppt/presentation.xml",
            (
                '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                '<p:sldIdLst><p:sldId id="256"/></p:sldIdLst>'
                f'<p:sldSz cx="{width}" cy="6858000"/></p:presentation>'
            ).encode(),
        ),
        (
            "ppt/_rels/presentation.xml.rels",
            (
                f'<Relationships><Relationship Id="r1" Target="{target}" '
                f'TargetMode="{"External" if external else "Internal"}"/></Relationships>'
            ).encode(),
        ),
    ]


def package(path, parts):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, content in parts:
                archive.writestr(name, content)
    return path


def test_admission_reads_both_self_contained_formats_without_rewriting(tmp_path):
    native = package(tmp_path / "native.deckcraft", native_parts())
    pptx = package(tmp_path / "native.pptx", pptx_parts())
    for path in (native, pptx):
        before = path.read_bytes()
        admission.validate_presentation_input(path)
        assert path.read_bytes() == before


@pytest.mark.parametrize(
    "suffix,parts",
    [
        (".deckcraft", native_parts(linked=True)),
        (".deckcraft", native_parts(width=5000)),
        (".deckcraft", native_parts(slides=33)),
        (".deckcraft", native_parts() + [("mimetype", admission.MIMETYPE)]),
        (".deckcraft", native_parts() + [("../outside", b"rejected")]),
        (".deckcraft", native_parts() + [("C:/absolute", b"rejected")]),
        (".pptx", pptx_parts(external=True)),
        (".pptx", pptx_parts(target="file:///outside/image.png")),
        (".pptx", pptx_parts(target="//outside/share/image.png")),
        (".pptx", pptx_parts(width=999999999)),
        (".pptx", pptx_parts() + [("ppt/vbaProject.bin", b"rejected")]),
        (".pptx", pptx_parts() + [("ppt/embeddings/oleObject1.bin", b"rejected")]),
        (".pptx", pptx_parts() + [("ppt/activeX/activeX1.bin", b"rejected")]),
        (".pptx", [("ppt/presentation.xml", b"<!DOCTYPE p [<!ENTITY x 'text'>]><p>&x;</p>")]),
    ],
)
def test_unbounded_or_externally_linked_packages_are_rejected(tmp_path, suffix, parts):
    path = package(tmp_path / ("input" + suffix), parts)
    with pytest.raises(ValueError, match="presentation admission"):
        admission.validate_presentation_input(path)


def test_zip_symlink_member_cannot_be_admitted(tmp_path):
    info = zipfile.ZipInfo("media/link")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    path = package(tmp_path / "link.deckcraft", native_parts() + [(info, b"/outside")])
    with pytest.raises(ValueError, match="links, special files"):
        admission.validate_presentation_input(path)


def test_compressed_member_and_aggregate_inflate_are_bounded(tmp_path, monkeypatch):
    path = package(tmp_path / "oversized.deckcraft", native_parts() + [("media/large", b"x" * 32768)])
    monkeypatch.setattr(admission, "MAX_ENTRY", 1024)
    with pytest.raises(ValueError, match="inflated ZIP entry"):
        admission.validate_presentation_input(path)
    monkeypatch.setattr(admission, "MAX_ENTRY", 65536)
    monkeypatch.setattr(admission, "MAX_TOTAL", 32000)
    with pytest.raises(ValueError, match="inflated ZIP total"):
        admission.validate_presentation_input(path)


def test_member_count_is_bounded_before_inflation(tmp_path, monkeypatch):
    path = package(tmp_path / "many.deckcraft", native_parts() + [("one", b"a"), ("two", b"b")])
    monkeypatch.setattr(admission, "MAX_ENTRIES", 3)
    with pytest.raises(ValueError, match="ZIP entry count"):
        admission.validate_presentation_input(path)


def test_bad_staged_package_is_rejected_before_native_spawn(monkeypatch, tmp_path):
    # Only bypass the unsupported local publication feature for this pure
    # preflight test. No native process or platform-specific copy is invoked.
    monkeypatch.setattr(policy, "require_publication_support", lambda: None)
    session = NativeSession(SessionConfig(cli=sys.executable, workspace=tmp_path))
    try:
        package(session.workspace.path("linked.pptx"), pptx_parts(external=True))
        with pytest.raises(ValueError, match="external OOXML"):
            session.call("open_presentation", {"path": "linked.pptx"})
        assert session.state == "new"
    finally:
        session.close()


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le", "utf-32-be"])
def test_xml_encoding_cannot_hide_a_document_type_or_entity(encoding):
    data = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE p [<!ENTITY x "expanded">]><p>&x;</p>'.encode(encoding)
    with pytest.raises(ValueError, match="presentation admission"):
        admission._xml(data)


def test_utf8_native_xml_with_non_ascii_text_still_parses():
    assert admission._xml('<?xml version="1.0" encoding="UTF-8"?><p>自有标题</p>'.encode()).text == "自有标题"


def png_bytes(*, width=1, height=1, color=2, extra_chunk=None):
    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color, 0, 0, 0))
        + (chunk(*extra_chunk) if extra_chunk else b"")
        + chunk(b"IDAT", zlib.compress(b"\0\x01\x02\x03"))
        + chunk(b"IEND", b"")
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"width": 2001},
        {"height": 0},
        {"color": 3},
        {"extra_chunk": (b"iCCP", b"profile")},
        {"extra_chunk": (b"acTL", b"animation")},
    ],
)
def test_png_admission_rejects_unbounded_or_unreviewed_image_surface(tmp_path, changes):
    path = tmp_path / "input.png"
    path.write_bytes(png_bytes(**changes))
    with pytest.raises(ValueError, match="presentation admission"):
        admission.validate_png_input(path)


def test_png_admission_retains_the_qualified_input_bytes(tmp_path):
    path = tmp_path / "input.png"
    original = png_bytes()
    path.write_bytes(original)
    admission.validate_png_input(path)
    assert path.read_bytes() == original


@pytest.mark.skipif(os.name != "posix", reason="descriptor-relative staged publication requires POSIX")
def test_rejected_stage_input_does_not_leave_a_private_copy(tmp_path):
    session = NativeSession(SessionConfig(cli=sys.executable, workspace=tmp_path))
    try:
        source = tmp_path / "input.png"
        source.write_bytes(png_bytes(width=2001))  # structurally valid PNG, geometry rejected
        with pytest.raises(ValueError, match="presentation admission"):
            session.stage_input(source, "input.png")
        assert not session.workspace.path("input.png").exists()
        # A corrected re-upload of the same logical name must succeed.
        source.write_bytes(png_bytes())
        session.stage_input(source, "input.png")
    finally:
        session.close()


@pytest.mark.parametrize("suffix", [".deckcraft", ".pptx"])
@pytest.mark.parametrize("valid", [True, False])
def test_embedded_png_uses_the_same_dimensions_and_chunk_contract(tmp_path, suffix, valid):
    picture = png_bytes(width=1 if valid else 2001)
    if suffix == ".deckcraft":
        parts = native_parts()
        manifest = json.loads(parts[1][1])
        manifest["presentation"]["media"] = [{"id": 7, "contentType": "image/png", "link": None}]
        parts[1] = ("presentation.json", json.dumps(manifest).encode())
        parts.append(("media/7", picture))
    else:
        parts = pptx_parts() + [("ppt/media/image1.png", picture)]
    path = package(tmp_path / ("embedded" + suffix), parts)
    if valid:
        admission.validate_presentation_input(path)
    else:
        with pytest.raises(ValueError, match="PNG geometry"):
            admission.validate_presentation_input(path)
