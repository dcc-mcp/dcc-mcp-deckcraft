"""Small malformed-container and proof-oracle regressions; no host is started."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import deckcraft_case_oracles as oracle
from scripts import native_acceptance as acceptance


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le", "utf-32-be"])
def test_encoded_xml_cannot_hide_dtd_or_entity_from_the_independent_oracle(encoding):
    payload = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE a [<!ENTITY x "expanded">]><a>&x;</a>'
    with pytest.raises(ValueError):
        oracle.xml(payload.encode(encoding))


@pytest.mark.parametrize(
    "field,value",
    [("repository", "another/product"), ("tag", "v0.10.0"), ("source_commit", "0" * 40), ("cli_sha256", "1" * 64)],
)
def test_runtime_receipt_cannot_mislabel_the_fixed_release_case(field, value):
    receipt = {
        "repository": "storytold/deckcraft",
        **acceptance.PROFILE,
        "license_mit_sha256": acceptance.LICENSES["LICENSE-MIT"],
        "license_apache_sha256": acceptance.LICENSES["LICENSE-APACHE"],
        "notice_sha256": acceptance.LICENSES["NOTICE"],
    }
    acceptance.validate_runtime_provenance(receipt, acceptance.PROFILE["cli_sha256"])
    receipt[field] = value
    with pytest.raises(ValueError):
        acceptance.validate_runtime_provenance(receipt, acceptance.PROFILE["cli_sha256"])


@pytest.fixture
def source_png():
    path = Path(__file__).parent / "fixtures/vectorcraft-qualified/reopened.png"
    if not path.is_file():
        pytest.skip("qualified original fixture has not yet been staged by the owner")
    data = path.read_bytes()
    assert oracle.digest(data) == oracle.SOURCE_SHA256
    return path, data


def write_zip(path, values):
    with zipfile.ZipFile(path, "w") as archive:
        for name, value in values.items():
            # Preserve raw ZIP names for negative cases even on Windows, where
            # ZipInfo's constructor normalizes backslashes before writing.
            entry = zipfile.ZipInfo()
            entry.filename = entry.orig_filename = name
            archive.writestr(entry, value)
    return path


def native_manifest():
    return {
        "format": "deckcraft",
        "version": 1,
        "generator": "oracle-fixture",
        "presentation": {
            "slideSize": {"width": 960, "height": 540},
            "slides": [
                {
                    "shapes": [
                        {"kind": {"type": "shape"}, "text": {"runs": [{"text": oracle.TITLE}]}},
                        {"kind": {"type": "picture", "fill": {"media": 7}}},
                        {"kind": {"type": "shape"}},
                    ]
                }
            ],
            "media": [{"id": 7, "contentType": "image/png", "link": None}],
        },
    }


def native_file(path, manifest, image):
    return write_zip(
        path,
        {
            "mimetype": "application/vnd.storyteller.deckcraft+zip",
            "presentation.json": json.dumps(manifest),
            "media/7": image,
        },
    )


def test_native_oracle_checks_slide_text_picture_reference_and_exact_media(tmp_path, source_png):
    _, image = source_png
    result = oracle.inspect_native(native_file(tmp_path / "valid.deckcraft", native_manifest(), image))
    assert result["embedded_png_sha256"] == oracle.SOURCE_SHA256
    assert result["shape_count"] == 3


@pytest.mark.parametrize(
    "corruption", ["title_only_in_props", "wrong_media", "linked_picture", "wrong_size", "boolean_version"]
)
def test_native_oracle_rejects_semantic_loss_even_with_a_valid_zip(tmp_path, source_png, corruption):
    _, image = source_png
    manifest = native_manifest()
    if corruption == "title_only_in_props":
        manifest["presentation"]["props"] = {"title": oracle.TITLE}
        manifest["presentation"]["slides"][0]["shapes"][0]["text"] = {"runs": []}
    elif corruption == "wrong_media":
        image = b"different image bytes"
    elif corruption == "linked_picture":
        manifest["presentation"]["media"][0]["link"] = "https://example.invalid/image.png"
    elif corruption == "wrong_size":
        manifest["presentation"]["slideSize"]["height"] = 539
    else:
        manifest["version"] = True
    with pytest.raises(ValueError):
        oracle.inspect_native(native_file(tmp_path / "bad.deckcraft", manifest, image))


def pptx_parts(image, *, x=64, external=False):
    p, a, r, rel = (oracle.NS[name] for name in ("p", "a", "r", "rel"))
    external_attribute = ' TargetMode="External"' if external else ""
    return {
        "ppt/presentation.xml": (
            f'<p:presentation xmlns:p="{p}" xmlns:r="{r}"><p:sldIdLst><p:sldId id="256" r:id="rSlide"/>'
            '</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/></p:presentation>'
        ),
        "ppt/_rels/presentation.xml.rels": (
            f'<Relationships xmlns="{rel}"><Relationship Id="rSlide" Type="{r}/slide" '
            f'Target="slides/slide1.xml"{external_attribute}/>'
            "</Relationships>"
        ),
        "ppt/slides/slide1.xml": (
            f'<p:sld xmlns:p="{p}" xmlns:a="{a}" xmlns:r="{r}"><p:cSld><p:spTree><p:sp>'
            f"<p:txBody><a:p><a:r><a:t>{oracle.TITLE}</a:t></a:r></a:p></p:txBody></p:sp>"
            '<p:pic><p:blipFill><a:blip r:embed="rImage"/></p:blipFill><p:spPr>'
            f'<a:xfrm><a:off x="{x * 12700}" y="2286000"/><a:ext cx="4064000" cy="2540000"/>'
            "</a:xfrm></p:spPr></p:pic></p:spTree></p:cSld></p:sld>"
        ),
        "ppt/slides/_rels/slide1.xml.rels": (
            f'<Relationships xmlns="{rel}"><Relationship Id="rImage" Type="{r}/image" '
            'Target="../media/image1.png"/></Relationships>'
        ),
        "ppt/media/image1.png": image,
    }


def test_ooxml_oracle_resolves_embedded_picture_and_independent_emu_geometry(tmp_path, source_png):
    _, image = source_png
    result = oracle.inspect_pptx(write_zip(tmp_path / "valid.pptx", pptx_parts(image)))
    assert result["embedded_png_sha256"] == oracle.SOURCE_SHA256
    assert result["picture_rect_points"] == [64, 180, 320, 200]


@pytest.mark.parametrize("corruption", ["wrong_image", "wrong_emu", "external_slide"])
def test_ooxml_oracle_rejects_media_geometry_and_link_loss(tmp_path, source_png, corruption):
    _, image = source_png
    parts = pptx_parts(
        b"other" if corruption == "wrong_image" else image,
        x=63 if corruption == "wrong_emu" else 64,
        external=corruption == "external_slide",
    )
    with pytest.raises(ValueError):
        oracle.inspect_pptx(write_zip(tmp_path / "bad.pptx", parts))


@pytest.mark.parametrize("name", ["../presentation.json", "/presentation.json", "media\\outside.png"])
def test_zip_oracle_refuses_ambiguous_paths_without_extracting(tmp_path, name):
    path = write_zip(tmp_path / "bad.zip", {name: b"data"})
    with pytest.raises(ValueError, match="ZIP path"):
        oracle.bounded_zip(path)


def test_zip_oracle_refuses_duplicate_members(tmp_path):
    path = tmp_path / "duplicate.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("presentation.json", b"one")
        with pytest.warns(UserWarning):
            archive.writestr("presentation.json", b"two")
    with pytest.raises(ValueError, match="member list"):
        oracle.bounded_zip(path)


@pytest.mark.parametrize(
    "data", [b'<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>', b'<!ENTITY x SYSTEM "https://example.invalid"><a/>']
)
def test_xml_oracle_rejects_entity_and_doctype_declarations(data):
    with pytest.raises(ValueError, match="declarations"):
        oracle.xml(data)


def test_png_oracle_does_not_accept_an_empty_or_single_color_slide(tmp_path):
    image_module = pytest.importorskip("PIL.Image")
    path = tmp_path / "blank.png"
    image_module.new("RGB", (960, 540), (36, 120, 229)).save(path)
    with pytest.raises(ValueError, match="sample differs"):
        oracle.inspect_png(path)


def test_real_core_asset_sync_is_path_free_conflict_checked_and_materialized(tmp_path, source_png):
    pytest.importorskip("dcc_mcp_core")
    from scripts.native_acceptance import sync_source

    source, _ = source_png
    output = tmp_path / "output"
    output.mkdir()
    args = SimpleNamespace(source_image=source, output=output)
    report = {"checks": []}
    result = sync_source(args, report)
    assert oracle.digest(result.read_bytes()) == oracle.SOURCE_SHA256
    assert report["asset_sync"]["optimistic_conflict_verified"]
    manifest = json.loads((output / "asset-sync-revision.json").read_text())
    assert manifest["revision"] == 1
    assert str(source) not in json.dumps(manifest) and str(output) not in json.dumps(manifest)
    assert all(check["ok"] for check in report["checks"])
