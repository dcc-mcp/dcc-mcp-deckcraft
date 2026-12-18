"""Private native files and no-overwrite POSIX publication, not an OS sandbox."""

from __future__ import annotations

import hashlib
import os
import re
import stat
import tempfile
from pathlib import Path

MAX_FILE_BYTES = 64 * 1024 * 1024
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")


def require_publication_support() -> None:
    if (
        os.name != "posix"
        or not hasattr(os, "O_NOFOLLOW")
        or not hasattr(os, "O_DIRECTORY")
        or os.open not in os.supports_dir_fd
        or os.unlink not in os.supports_dir_fd
    ):
        raise RuntimeError("native mutations require POSIX dir_fd/O_NOFOLLOW publication support")


def logical_name(value: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value) or value in (".", ".."):
        raise ValueError("path must be a simple artifact basename, without traversal or directories")
    return value


class Workspace:
    def __init__(self, root: Path):
        supplied = Path(root).expanduser()
        if supplied.is_symlink():
            raise ValueError("workspace root must not be a symlink")
        self.root = supplied.resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("workspace must be an existing dedicated directory")
        # mkdtemp creates a unique task-private directory, mode 0700 on POSIX.
        self.private = Path(tempfile.mkdtemp(prefix=".deckcraft-native-", dir=self.root))

    def path(self, name: str) -> Path:
        return self.private / logical_name(name)

    def read_private(self, name: str, *, limit: int = MAX_FILE_BYTES) -> bytes:
        """Inspect one bounded regular snapshot, never a substituted FIFO/link."""
        require_publication_support()
        directory = os.open(self.private, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        descriptor = None
        try:
            descriptor = os.open(logical_name(name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            before = os.fstat(descriptor)
            if not stat.S_ISREG(before.st_mode) or not 0 <= before.st_size <= limit:
                raise ValueError("native snapshot must be a bounded regular file")
            parts, count = [], 0
            while part := os.read(descriptor, min(1024 * 1024, limit + 1 - count)):
                parts.append(part)
                count += len(part)
                if count > limit:
                    raise ValueError("native snapshot grew beyond its byte bound")
            after = os.fstat(descriptor)
            if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                after.st_dev,
                after.st_ino,
                after.st_size,
                after.st_mtime_ns,
            ) or count != before.st_size:
                raise ValueError("native snapshot changed during inspection")
            return b"".join(parts)
        finally:
            if descriptor is not None:
                os.close(descriptor)
            os.close(directory)

    def discard_private(self, name: str) -> None:
        """Remove one staged private artifact after an admission check fails."""
        require_publication_support()
        name = logical_name(name)
        directory = os.open(self.private, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            try:
                if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                    raise ValueError("staged artifact must be a regular file")
            finally:
                os.close(descriptor)
            os.unlink(name, dir_fd=directory)
        finally:
            os.close(directory)

    def publish_snapshot(self, name: str, data: bytes) -> dict:
        """Publish precisely the bytes admitted by the product validator."""
        require_publication_support()
        name = logical_name(name)
        if not isinstance(data, bytes) or len(data) > MAX_FILE_BYTES:
            raise ValueError("published snapshot must be bounded bytes")
        directory = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        descriptor, created = None, False
        try:
            descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
            created = True
            view = memoryview(data)
            while view:
                written = os.write(descriptor, view)
                if written <= 0:
                    raise OSError("snapshot write did not progress")
                view = view[written:]
            os.fsync(descriptor)
            return {"path": str(self.root / name), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        except BaseException:
            if created:
                os.unlink(name, dir_fd=directory)
            raise
        finally:
            if descriptor is not None:
                os.close(descriptor)
            os.close(directory)

    def stage(self, source: Path, name: str | None = None) -> dict:
        require_publication_support()
        source = Path(source).absolute()
        name = logical_name(name if name is not None else source.name)
        # The caller explicitly selects a source. Never follow its final symlink.
        source_fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            return self._copy_new(source_fd, self.private, name)
        finally:
            os.close(source_fd)

    def publish(self, name: str) -> dict:
        require_publication_support()
        name = logical_name(name)
        private_fd = os.open(self.private, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            source_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=private_fd)
            try:
                return self._copy_new(source_fd, self.root, name)
            finally:
                os.close(source_fd)
        finally:
            os.close(private_fd)

    @staticmethod
    def _copy_new(source_fd: int, destination: Path, name: str) -> dict:
        metadata = os.fstat(source_fd)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_FILE_BYTES:
            raise ValueError("artifact must be a regular file of at most 64 MiB")
        root_fd = os.open(destination, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        output_fd = None
        created = False
        try:
            output_fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=root_fd)
            created = True
            digest = hashlib.sha256()
            count = 0
            while chunk := os.read(source_fd, 1024 * 1024):
                count += len(chunk)
                if count > MAX_FILE_BYTES:
                    raise ValueError("artifact grew beyond 64 MiB")
                digest.update(chunk)
                view = memoryview(chunk)
                while view:
                    written = os.write(output_fd, view)
                    if written <= 0:
                        raise OSError("artifact write did not progress")
                    view = view[written:]
            os.fsync(output_fd)
            return {"path": str(destination / name), "bytes": count, "sha256": digest.hexdigest()}
        except BaseException:
            if created:
                os.unlink(name, dir_fd=root_fd)
            raise
        finally:
            if output_fd is not None:
                os.close(output_fd)
            os.close(root_fd)
