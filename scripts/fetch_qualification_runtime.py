"""Fetch one audited official DeckCraft CLI for opt-in Linux qualification.

Adapted from the MIT DCC-MCP qualification fetchers. It never starts a program,
installs an editor or extracts the GUI. This is a test-only product-local tool.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import platform
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

REPOSITORY = "storytold/deckcraft"
PROFILE = {
    "tag": "v0.11.1",
    "source_commit": "9ec39267931c0163dd5648c879043edcb9603cb8",
    "archive": "deckcraft-0.11.1-linux-x86_64.tar.gz",
    "archive_bytes": 81604109,
    "archive_sha256": "7bf57a10a4fcf7673ecb669b64e0e545475780ef3e4ee6bf603aeb00f544e69c",
    "checksum_file_sha256": "3ac9bfe620986f1c37234367b74c0f518aeb0e3b77c7b1ff8a97737275fb5337",
    "cli_member": "deckcraft-0.11.1-linux-x86_64/bin/deckcraft-cli",
    "cli_bytes": 71904832,
    "cli_sha256": "a84d1de57a9d8ba9d59aabfb13e8548bd078524afa6036fdbd197d96e9ec9657",
}
LICENSES = {
    "LICENSE-MIT": "90e96fef569474cd526350e716e4b05dd32f179ca96d39d61e6b928485e35406",
    "LICENSE-APACHE": "0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594",
    "NOTICE": "e1a258c4eaf704ef7bc0592784ca3b406144d35fd0f5a045c84ae55e0f1bb6e0",
}
MAX_CLI = 128 * 1024 * 1024


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def verify_tag():
    result = subprocess.run(
        ["gh", "api", f"repos/{REPOSITORY}/commits/{PROFILE['tag']}", "--jq", ".sha"],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.stdout.strip() != PROFILE["source_commit"]:
        raise ValueError("official tag no longer resolves to the audited source")


def fetch_source_licenses(output):
    destination = output / "licenses"
    destination.mkdir(mode=0o700)
    for name, expected in LICENSES.items():
        result = subprocess.run(
            ["gh", "api", f"repos/{REPOSITORY}/contents/{name}?ref={PROFILE['source_commit']}", "--jq", ".content"],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        encoded = result.stdout.replace("\n", "").replace("\r", "")
        if len(encoded) > 128 * 1024:
            raise ValueError("official license response exceeds profile")
        raw = base64.b64decode(encoded, validate=True)
        if not 0 < len(raw) <= 65536 or hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("official source license/NOTICE differs from audited bytes")
        with (destination / name).open("xb") as stream:
            stream.write(raw)
    return dict(LICENSES)


def extract_cli(archive, output):
    with tarfile.open(archive, "r:gz") as bundle:
        members = bundle.getmembers()
        if not 0 < len(members) <= 4096:
            raise ValueError("official archive member count differs")
        seen, selected = set(), []
        for member in members:
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts or "\\" in member.name or member.name in seen:
                raise ValueError("unsafe or duplicate official archive member")
            seen.add(member.name)
            if member.name == PROFILE["cli_member"]:
                selected.append(member)
        if len(selected) != 1 or not selected[0].isfile():
            raise ValueError("one exact regular CLI archive member is required")
        member = selected[0]
        if not 0 < member.size <= MAX_CLI or member.size != PROFILE["cli_bytes"]:
            raise ValueError("official CLI size differs")
        source = bundle.extractfile(member)
        if source is None:
            raise ValueError("CLI archive member cannot be read")
        target = output / "deckcraft-cli"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with source, os.fdopen(os.open(target, flags, 0o700), "wb") as destination:
            shutil.copyfileobj(source, destination, length=1024 * 1024)
        if target.stat().st_size != PROFILE["cli_bytes"] or digest(target) != PROFILE["cli_sha256"]:
            raise ValueError("official CLI hash/size mismatch; nothing will run")
        return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if platform.system() != "Linux" or platform.machine().lower() not in {"x86_64", "amd64"}:
        parser.error("this audited runtime profile is Linux x86_64 only")
    verify_tag()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    source_licenses = fetch_source_licenses(output)
    with tempfile.TemporaryDirectory(prefix="official-download-", dir=output) as download:
        subprocess.run(
            [
                "gh",
                "release",
                "download",
                PROFILE["tag"],
                "--repo",
                REPOSITORY,
                "--pattern",
                PROFILE["archive"],
                "--pattern",
                "SHA256SUMS.txt",
                "--dir",
                download,
            ],
            check=True,
            timeout=120,
        )
        archive, sums = Path(download) / PROFILE["archive"], Path(download) / "SHA256SUMS.txt"
        if archive.stat().st_size != PROFILE["archive_bytes"] or not 0 < sums.stat().st_size <= 65536:
            raise ValueError("official artifact length differs")
        if digest(archive) != PROFILE["archive_sha256"] or digest(sums) != PROFILE["checksum_file_sha256"]:
            raise ValueError("official archive/checksum hashes differ; nothing will execute")
        rows = [line.split(maxsplit=1) for line in sums.read_text(encoding="utf-8").splitlines() if line.strip()]
        matching = [row[0] for row in rows if len(row) == 2 and row[1].lstrip(" *") == PROFILE["archive"]]
        if matching != [PROFILE["archive_sha256"]]:
            raise ValueError("official archive checksum is missing or ambiguous")
        cli = extract_cli(archive, output)
    receipt = {
        "repository": REPOSITORY,
        **PROFILE,
        "root_code_license": "MIT OR Apache-2.0 root code; separate third-party and mark terms remain",
        "license_mit_sha256": source_licenses["LICENSE-MIT"],
        "license_apache_sha256": source_licenses["LICENSE-APACHE"],
        "notice_sha256": source_licenses["NOTICE"],
        "license_sources": {
            name: f"https://github.com/{REPOSITORY}/blob/{PROFILE['source_commit']}/{name}" for name in source_licenses
        },
        "cli_bytes": cli.stat().st_size,
        "cli_sha256": digest(cli),
        "gui_or_installer_launched": False,
        "vendor_executed_by_fetcher": False,
    }
    (output / "provenance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
