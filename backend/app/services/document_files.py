"""Filesystem-backed Markdown documents, with a private metadata index.

Only index-generated basenames are used. The directory is configured by the
operator, never by an HTTP request. A single Gunicorn worker serialises
application operations; do not edit the index concurrently from outside the app.
"""

import json
import os
import re
import stat
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

_LOCK = threading.RLock()
_FILENAME = re.compile(r"[0-9]+-[a-z0-9-]+\.md\Z")
_FIELDS = ("id", "parent_id", "title", "sort_order", "created_at", "updated_at", "filename")


class DocumentStoreError(Exception):
    def __init__(self, message, status=503):
        super().__init__(message)
        self.status = status


def _now():
    return datetime.now(timezone.utc).isoformat()


def _integer(value):
    return type(value) is int


class FileDocumentStore:
    """Keep Markdown in regular files and only hierarchy metadata in index.json."""

    def __init__(self, directory):
        root = Path(directory)
        if root.is_symlink() or not root.is_dir():
            raise DocumentStoreError("Document directory is missing or invalid")
        self.root = root.resolve()

    def _read(self, name):
        path = self.root / name
        if path.is_symlink() or path.resolve().parent != self.root:
            raise DocumentStoreError("Invalid document file")
        # O_NOFOLLOW protects against accidental or malicious symlink replacement
        # on the Linux deployment. Regular-file checking also rejects special files.
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise DocumentStoreError("Invalid document file")
            return handle.read().decode("utf-8")

    def _write(self, name, text):
        path = self.root / name
        if path.is_symlink() or path.resolve().parent != self.root:
            raise DocumentStoreError("Invalid document file")
        fd, tmp = tempfile.mkstemp(prefix=".hlh-", dir=self.root)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(text.encode("utf-8"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def _index(self):
        try:
            index = json.loads(self._read("index.json"))
            self._validate(index)
            return index
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise DocumentStoreError("Document index is missing or invalid") from exc

    @staticmethod
    def _validate(index):
        if not isinstance(index, dict) or index.get("version") != 1:
            raise DocumentStoreError("Invalid document index version")
        docs = index.get("documents")
        next_id = index.get("next_id")
        if not isinstance(docs, list) or not _integer(next_id) or next_id < 1:
            raise DocumentStoreError("Invalid document index")
        by_id = {}
        filenames = set()
        for row in docs:
            if not isinstance(row, dict) or set(row) != set(_FIELDS):
                raise DocumentStoreError("Invalid document metadata")
            ident = row["id"]
            name = row["filename"]
            if (not _integer(ident) or ident < 1 or ident in by_id
                    or not isinstance(name, str) or not _FILENAME.fullmatch(name)
                    or not name.startswith(f"{ident:03d}-") or name in filenames
                    or not _integer(row["sort_order"])
                    or any(not isinstance(row[key], str) for key in ("title", "created_at", "updated_at"))):
                raise DocumentStoreError("Invalid document metadata")
            parent = row["parent_id"]
            if parent is not None and not _integer(parent):
                raise DocumentStoreError("Invalid document parent")
            by_id[ident] = row
            filenames.add(name)
        if next_id <= max(by_id, default=0):
            raise DocumentStoreError("Invalid next document ID")
        for ident, row in by_id.items():
            seen = {ident}
            parent = row["parent_id"]
            while parent is not None:
                if parent not in by_id or parent in seen:
                    raise DocumentStoreError("Invalid or cyclic document hierarchy")
                seen.add(parent)
                parent = by_id[parent]["parent_id"]

    def _save_index(self, index):
        self._validate(index)
        self._write("index.json", json.dumps(index, indent=2, ensure_ascii=False) + "\n")

    @staticmethod
    def _find(index, ident):
        for row in index["documents"]:
            if row["id"] == ident:
                return row
        raise DocumentStoreError("Document not found", 404)

    def _document(self, row):
        result = {k: v for k, v in row.items() if k != "filename"}
        result["content"] = self._read(row["filename"])
        return result

    @staticmethod
    def _fields(data, row, index, allowed):
        if not isinstance(data, dict):
            raise DocumentStoreError("Request body must be an object", 400)
        for key in allowed:
            if key not in data:
                continue
            value = data[key]
            if key in ("title", "content") and not isinstance(value, str):
                raise DocumentStoreError(f"{key} must be text", 400)
            if key == "sort_order" and not _integer(value):
                raise DocumentStoreError("sort_order must be an integer", 400)
            if key == "parent_id" and value is not None and not _integer(value):
                raise DocumentStoreError("parent_id must be an integer or null", 400)
            if key != "content":
                row[key] = value
        try:
            FileDocumentStore._validate(index)
        except DocumentStoreError as exc:
            raise DocumentStoreError("Invalid document hierarchy or metadata", 400) from exc

    def list(self):
        with _LOCK:
            index = self._index()
            return [self._document(row) for row in sorted(
                index["documents"], key=lambda row: (row["sort_order"], row["id"]))]

    def get(self, ident):
        with _LOCK:
            return self._document(self._find(self._index(), ident))

    def create(self, data):
        with _LOCK:
            if not isinstance(data, dict):
                raise DocumentStoreError("Request body must be an object", 400)
            index = self._index()
            ident = index["next_id"]
            title = data.get("title", "Untitled")
            if not isinstance(title, str):
                raise DocumentStoreError("title must be text", 400)
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:100] or "document"
            name = f"{ident:03d}-{slug}.md"
            if os.path.lexists(self.root / name):
                raise DocumentStoreError("Document filename already exists")
            timestamp = _now()
            row = dict(id=ident, parent_id=None, title=title, sort_order=0,
                       created_at=timestamp, updated_at=timestamp, filename=name)
            index["documents"].append(row)
            index["next_id"] += 1
            self._fields(data, row, index, ("title", "parent_id", "sort_order", "content"))
            self._write(name, data.get("content", ""))
            try:
                self._save_index(index)
            except Exception:
                (self.root / name).unlink()
                raise
            return self._document(row)

    def update(self, ident, data, move=False):
        with _LOCK:
            index = self._index()
            row = self._find(index, ident)
            current = self._document(row)
            allowed = ("parent_id", "sort_order") if move else ("title", "parent_id", "sort_order", "content")
            self._fields(data, row, index, allowed)
            row["updated_at"] = _now()
            changed = not move and "content" in data and data["content"] != current["content"]
            if changed:
                self._write(row["filename"], data["content"])
            try:
                self._save_index(index)
            except Exception:
                if changed:
                    self._write(row["filename"], current["content"])
                raise
            return self._document(row)

    def delete(self, ident):
        with _LOCK:
            index = self._index()
            row = self._find(index, ident)
            self._document(row)  # Verify the target is a regular, readable file first.
            index["documents"].remove(row)
            for child in index["documents"]:
                if child["parent_id"] == ident:
                    child["parent_id"] = None
                    child["updated_at"] = _now()
            self._save_index(index)
            # If interrupted here the unindexed Markdown file remains recoverable.
            # Unlike removing a referenced file first, the index remains consistent.
            (self.root / row["filename"]).unlink()
