import json
import os
from pathlib import Path

import pytest

from dcc_mcp_deckcraft.host import resolve_cli


def executable(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    path.chmod(path.stat().st_mode | 0o111)
    return path.resolve()


def test_invalid_explicit_configuration_never_falls_back(monkeypatch, tmp_path):
    found = executable(tmp_path / "path-cli")
    monkeypatch.setattr("shutil.which", lambda _: str(found))
    with pytest.raises(FileNotFoundError):
        resolve_cli(tmp_path / "missing")
    with pytest.raises(ValueError, match="empty"):
        resolve_cli("")


def test_constructor_precedes_environment_and_path(monkeypatch, tmp_path):
    selected = executable(tmp_path / "own-cli")
    monkeypatch.setenv("DECKCRAFT_CLI", "not-selected")
    assert resolve_cli(selected) == (selected, "constructor")


def test_deck_environment_wins_over_sibling_and_path_without_executing(monkeypatch, tmp_path):
    selected = executable(tmp_path / "deck-cli")
    other = executable(tmp_path / "effect-cli")
    monkeypatch.setenv("DECKCRAFT_CLI", str(selected))
    monkeypatch.setenv("EFFECTCRAFT_CLI", str(other))
    monkeypatch.setattr("shutil.which", lambda _: pytest.fail("explicit Deck configuration must win"))
    assert resolve_cli() == (selected, "environment")


def test_sibling_environment_is_ignored_and_invalid_deck_environment_never_falls_back(monkeypatch, tmp_path):
    selected = executable(tmp_path / "deck-path-cli")
    monkeypatch.delenv("DECKCRAFT_CLI", raising=False)
    monkeypatch.setenv("EFFECTCRAFT_CLI", "invalid-sibling-path")
    monkeypatch.setattr("shutil.which", lambda _: str(selected))
    assert resolve_cli() == (selected, "PATH")
    monkeypatch.setenv("DECKCRAFT_CLI", str(tmp_path / "missing-deck-cli"))
    with pytest.raises(FileNotFoundError):
        resolve_cli()
    monkeypatch.setenv("DECKCRAFT_CLI", "")
    with pytest.raises(ValueError, match="DECKCRAFT_CLI"):
        resolve_cli()


@pytest.mark.skipif(os.name != "posix", reason="optional manifest requires no-follow/nonblocking descriptors")
def test_launcher_reads_real_bounded_apps_manifest(monkeypatch, tmp_path):
    launcher = tmp_path / "launcher"
    launcher.mkdir()
    gui = executable(tmp_path / "installed" / "deckcraft.exe")
    cli = executable(gui.parent / ("deckcraft-cli.exe" if os.name == "nt" else "deckcraft-cli"))
    (launcher / "installed.json").write_text(json.dumps({"apps": {"deckcraft": {"path": str(gui)}}}))
    monkeypatch.delenv("DECKCRAFT_CLI", raising=False)
    monkeypatch.setenv("ARTCRAFT_LAUNCHER_DATA_DIR", str(launcher))
    monkeypatch.setattr("shutil.which", lambda _: None)
    assert resolve_cli() == (cli, "Launcher hint")


def test_large_launcher_manifest_is_not_read(monkeypatch, tmp_path):
    launcher = tmp_path / "launcher"
    launcher.mkdir()
    (launcher / "installed.json").write_bytes(b" " * (1024 * 1024 + 1))
    monkeypatch.delenv("DECKCRAFT_CLI", raising=False)
    monkeypatch.setattr("shutil.which", lambda _: None)
    monkeypatch.setattr("dcc_mcp_deckcraft.host._launcher_directories", lambda: [launcher])
    monkeypatch.setattr("dcc_mcp_deckcraft.host._executable", lambda _: (_ for _ in ()).throw(FileNotFoundError()))
    original = Path.open

    def guarded(path, *args, **kwargs):
        assert path.name != "installed.json"
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded)
    assert resolve_cli()[0] is None


@pytest.mark.skipif(os.name != "posix", reason="POSIX nonblocking/no-follow descriptor probe")
def test_fifo_and_final_symlink_launcher_hints_are_refused_without_blocking(monkeypatch, tmp_path):
    monkeypatch.delenv("DECKCRAFT_CLI", raising=False)
    monkeypatch.setattr("shutil.which", lambda _: None)
    monkeypatch.setattr("dcc_mcp_deckcraft.host._launcher_directories", lambda: [tmp_path])
    attempted = []

    def absent(path):
        attempted.append(path)
        raise FileNotFoundError(path)

    monkeypatch.setattr("dcc_mcp_deckcraft.host._executable", absent)
    fifo = tmp_path / "installed.json"
    os.mkfifo(fifo)
    assert resolve_cli()[0] is None
    target = tmp_path / "regular.json"
    target.write_text(json.dumps({"apps": {"deckcraft": {"path": str(tmp_path / "injected")}}}))
    fifo.unlink()
    fifo.symlink_to(target)
    assert resolve_cli()[0] is None
    assert all("injected" not in str(path) for path in attempted)


def test_optional_launcher_manifest_is_skipped_without_descriptor_contract(monkeypatch, tmp_path):
    monkeypatch.delenv("DECKCRAFT_CLI", raising=False)
    monkeypatch.setattr("shutil.which", lambda _: None)
    monkeypatch.delattr(os, "O_NOFOLLOW", raising=False)
    monkeypatch.setattr("dcc_mcp_deckcraft.host._launcher_directories", lambda: [tmp_path])
    monkeypatch.setattr("dcc_mcp_deckcraft.host._executable", lambda _: (_ for _ in ()).throw(FileNotFoundError()))
    monkeypatch.setattr(os, "open", lambda *args, **kwargs: pytest.fail("optional manifest must not be opened"))
    assert resolve_cli()[0] is None
