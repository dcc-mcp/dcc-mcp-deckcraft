from pathlib import Path
from types import SimpleNamespace

import pytest

from dcc_mcp_deckcraft import policy


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    # This pure policy test does not pretend to prove POSIX publication on Windows.
    monkeypatch.setattr(policy, "require_publication_support", lambda: None)
    private = tmp_path / "private"
    private.mkdir()
    return SimpleNamespace(root=tmp_path, private=private, path=lambda name: private / name)


@pytest.mark.parametrize(
    "name,args",
    [
        ("run_command", {"command": "file.export"}),
        ("call_app", {"method": "screenshot"}),
        ("save_presentation", {"path": "../escape.pptx"}),
        ("save_presentation", {"path": "bad.pdf"}),
        ("save_presentation", {"path": "ok.pptx", "extra": "outside"}),
        ("open_presentation", {"path": "not-staged.deckcraft"}),
        ("insert_picture", {"path": "not-staged.png", "data": "unsafe-inline"}),
        ("export", {"path": "all.png", "all": True}),
        ("export", {"path": "all.png", "all": 0}),
        ("export", {"path": "bad.png", "scale": 3}),
        ("export", {"path": "bad.png", "scale": True}),
        ("export", {"path": "bad.png", "scale": float("inf")}),
        ("export", {"path": "bad.png", "slide": False}),
        ("export", {"path": "bad.png", "options": {"directory": "/outside"}}),
        ("export", {"path": "bad.pdf", "layout": "handouts"}),
        ("export", {"path": "bad.pdf", "dpi": 600}),
        ("export", {"path": "bad.pdf", "slides": [0, 1]}),
        ("export", {"path": "bad.pdf", "slides": []}),
        ("export", {"path": "bad.pdf", "slides": [True]}),
        ("export", {"path": "bad.pdf", "textLayer": 1}),
        ("export", {"path": "bad.png", "format": "pdf"}),
        ("export", {"path": "bad.gif", "format": "gif"}),
        ("new_presentation", {"theme": "unreviewed-external-template"}),
        ("new_presentation", {"blank": 1}),
        ("add_slide", {"layout": "import-template"}),
        ("add_text_box", {"x": 0, "y": 0, "w": 10, "text": "a", "size": 200}),
        ("add_shape", {"preset": "rect", "w": -1}),
        ("add_text_box", {"text": "x" * 8193}),
        ("inspect_slide", {"index": -1}),
    ],
)
def test_unsupported_or_unbounded_surface_is_rejected(workspace, name, args):
    with pytest.raises((ValueError, FileExistsError)):
        policy.prepare_call(name, args, workspace)


@pytest.mark.parametrize("extension", [".deckcraft", ".pptx"])
def test_new_presentation_save_rewrites_owned_path_without_mutating_arguments(workspace, extension):
    request = {"path": "authored" + extension}
    prepared, output = policy.prepare_call("save_presentation", request, workspace)
    assert request == {"path": "authored" + extension}
    assert prepared == {"path": str(workspace.private / request["path"])}
    assert output == request["path"]


@pytest.mark.parametrize("location", ["private", "root"])
def test_publication_never_overwrites_a_preexisting_file(workspace, location):
    (getattr(workspace, location) / "old.pptx").write_bytes(b"retain")
    with pytest.raises(FileExistsError):
        policy.prepare_call("save_presentation", {"path": "old.pptx"}, workspace)


def test_staged_picture_only_path_is_rewritten_and_inline_data_remains_disabled(workspace):
    source = workspace.private / "frame.png"
    source.write_bytes((Path(__file__).parent / "fixtures/vectorcraft-qualified/reopened.png").read_bytes())
    prepared, output = policy.prepare_call(
        "insert_picture", {"path": "frame.png", "x": 64, "y": 180, "w": 320, "h": 200}, workspace
    )
    assert prepared["path"] == str(source) and output is None
    with pytest.raises(ValueError):
        policy.prepare_call("insert_picture", {"path": "frame.png", "data": "hidden-source"}, workspace)


def test_png_and_pdf_export_are_single_file_bounded_formats(workspace):
    prepared, name = policy.prepare_call(
        "export", {"path": "frame.png", "slide": 0, "scale": 1, "all": False}, workspace
    )
    assert name == "frame.png" and prepared["format"] == "png"
    prepared, name = policy.prepare_call(
        "export", {"path": "slide.pdf", "dpi": 72, "slides": [0], "textLayer": True}, workspace
    )
    assert name == "slide.pdf" and prepared["format"] == "pdf"
    assert Path(prepared["path"]).parent == workspace.private
