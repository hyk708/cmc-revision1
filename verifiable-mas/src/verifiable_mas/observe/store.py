import base64
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from typing import Annotated, cast

from pydantic import Field

from verifiable_mas.core.commitment import commit_bytes
from verifiable_mas.core.models import Digest, Identifier, WireModel


class OpenCaptureError(RuntimeError):
    """An unfinished observation prevents a completeness claim."""


class StoredOpening(WireModel):
    scope_id: Identifier
    event_id: Identifier
    opening_hex: Digest = Field(repr=False)
    raw_base64: str = Field(repr=False)


class PrivateWitnessRecord(WireModel):
    scope_id: Identifier
    event_id: Identifier
    commitment: Digest
    raw_bytes: bytes = Field(repr=False)
    opening: Annotated[bytes, Field(min_length=32, max_length=32, repr=False)]


class WitnessStore:
    def __init__(self, directory: Path | str | None = None) -> None:
        database = ":memory:"
        if directory is not None:
            path = Path(directory)
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            file = path / "witnesses.sqlite3"
            file.touch(mode=0o600, exist_ok=True)
            database = str(file)
        self._lock: RLock = RLock()
        self._db: sqlite3.Connection = sqlite3.connect(
            database, isolation_level=None, check_same_thread=False
        )
        _ = self._db.executescript("""
            CREATE TABLE IF NOT EXISTS witnesses (
                scope TEXT, event TEXT, raw BLOB NOT NULL, opening BLOB NOT NULL,
                PRIMARY KEY(scope, event)
            );
            CREATE TABLE IF NOT EXISTS captures (id TEXT PRIMARY KEY);
        """)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def begin_capture(self, capture_id: str) -> None:
        with self._lock:
            try:
                _ = self._db.execute("INSERT INTO captures VALUES (?)", (capture_id,))
            except sqlite3.IntegrityError as exc:
                raise OpenCaptureError("capture already open") from exc

    def finish_capture(self, capture_id: str) -> None:
        with self._lock:
            if self._db.execute("DELETE FROM captures WHERE id=?", (capture_id,)).rowcount != 1:
                raise KeyError(capture_id)

    def has_open_captures(self) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM captures LIMIT 1").fetchone() is not None

    @contextmanager
    def closure_guard(self) -> Generator[None, None, None]:
        """Serialize the closure decision against capture starts, including other connections."""
        with self._lock:
            _ = self._db.execute("BEGIN IMMEDIATE")
            try:
                if self.has_open_captures():
                    raise OpenCaptureError("cannot close scope with open captures")
                yield
            finally:
                self._db.commit()

    def record_private(
        self, scope_id: str, event_id: str, raw_bytes: bytes, *, opening: bytes | None = None
    ) -> PrivateWitnessRecord:
        binding = commit_bytes(raw_bytes, opening=opening)
        witness = PrivateWitnessRecord(
            scope_id=scope_id,
            event_id=event_id,
            raw_bytes=raw_bytes,
            opening=binding.opening,
            commitment=binding.commitment,
        )
        with self._lock:
            try:
                _ = self._db.execute(
                    "INSERT INTO witnesses VALUES (?, ?, ?, ?)",
                    (scope_id, event_id, raw_bytes, witness.opening),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("witness already exists") from exc
        return witness

    def get_opening(self, scope_id: str, event_id: str) -> StoredOpening:
        with self._lock:
            row = cast(
                tuple[bytes, bytes] | None,
                self._db.execute(
                    "SELECT raw, opening FROM witnesses WHERE scope=? AND event=?",
                    (scope_id, event_id),
                ).fetchone(),
            )
        if row is None:
            raise KeyError((scope_id, event_id))
        raw, opening = row
        return StoredOpening(
            scope_id=scope_id,
            event_id=event_id,
            opening_hex=opening.hex(),
            raw_base64=base64.b64encode(raw).decode("ascii"),
        )
