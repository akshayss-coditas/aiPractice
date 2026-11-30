from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date as Date
from datetime import datetime
from pathlib import Path
from typing import Optional

from src.models import DateSource, IngestionStatus, Note, new_id

_TITLE_RE = re.compile(r"^#\s*Meeting:\s*(.+?)\s*$", re.MULTILINE)
_DATE_RE = re.compile(r"^Date:\s*(\d{4}-\d{2}-\d{2})\s*$", re.MULTILINE)
_ATTENDEES_RE = re.compile(r"^Attendees:\s*(.+?)\s*$", re.MULTILINE)
_NON_MEETING_RE = re.compile(r"not a meeting note", re.IGNORECASE)


class NoteStore:
    """In-memory note repository keyed by (source_path, content_hash) for idempotency."""

    def __init__(self) -> None:
        self._notes: dict[str, Note] = {}
        self._keys: dict[tuple[str, str], str] = {}

    def get(self, note_id: str) -> Optional[Note]:
        return self._notes.get(note_id)

    def all(self) -> list[Note]:
        return list(self._notes.values())

    def upsert(self, note: Note) -> Note:
        key = (note.source_path, note.content_hash)
        existing_id = self._keys.get(key)
        if existing_id is not None:
            return self._notes[existing_id]
        self._keys[key] = note.id
        self._notes[note.id] = note
        return note


@dataclass
class IngestionResult:
    source_path: str
    note_id: Optional[str]
    ingestion_status: IngestionStatus


@dataclass
class IngestionReport:
    batch_id: str
    results: list[IngestionResult]

    @property
    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for r in self.results:
            counts[r.ingestion_status.value] = counts.get(r.ingestion_status.value, 0) + 1
        return counts


def _parse_metadata(text: str) -> tuple[Optional[str], Optional[Date], list[str]]:
    title_match = _TITLE_RE.search(text)
    date_match = _DATE_RE.search(text)
    attendees_match = _ATTENDEES_RE.search(text)

    title = title_match.group(1) if title_match else None
    meeting_date = Date.fromisoformat(date_match.group(1)) if date_match else None
    attendees = (
        [name.strip() for name in attendees_match.group(1).split(",") if name.strip()]
        if attendees_match
        else []
    )
    return title, meeting_date, attendees


def ingest_file(path: Path, store: NoteStore) -> IngestionResult:
    raw_bytes = path.read_bytes()
    source_path = str(path)

    if len(raw_bytes) == 0:
        note = Note(
            id=new_id("n"),
            source_path=source_path,
            content_hash=hashlib.sha256(raw_bytes).hexdigest(),
            raw_content="",
            title=None,
            meeting_date=None,
            date_source=None,
            attendees=[],
            metadata_complete=False,
            ingestion_status=IngestionStatus.EMPTY,
        )
        stored = store.upsert(note)
        return IngestionResult(source_path, stored.id, IngestionStatus.EMPTY)

    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        note = Note(
            id=new_id("n"),
            source_path=source_path,
            content_hash=hashlib.sha256(raw_bytes).hexdigest(),
            raw_content="",
            title=None,
            meeting_date=None,
            date_source=None,
            attendees=[],
            metadata_complete=False,
            ingestion_status=IngestionStatus.UNREADABLE,
        )
        stored = store.upsert(note)
        return IngestionResult(source_path, None, IngestionStatus.UNREADABLE)

    content_hash = hashlib.sha256(raw_bytes).hexdigest()
    title, meeting_date, attendees = _parse_metadata(text)
    date_source = DateSource.HEADER if meeting_date is not None else DateSource.FILE_METADATA
    if meeting_date is None:
        meeting_date = datetime.fromtimestamp(path.stat().st_mtime).date()

    metadata_complete = title is not None and date_source == DateSource.HEADER and bool(attendees)
    likely_non_meeting = bool(_NON_MEETING_RE.search(text))

    note = Note(
        id=new_id("n"),
        source_path=source_path,
        content_hash=content_hash,
        raw_content=text,
        title=title,
        meeting_date=meeting_date,
        date_source=date_source,
        attendees=attendees,
        metadata_complete=metadata_complete,
        ingestion_status=IngestionStatus.PARSED,
        likely_non_meeting=likely_non_meeting,
    )
    stored = store.upsert(note)
    return IngestionResult(source_path, stored.id, IngestionStatus.PARSED)


def ingest_directory(source_dir: Path, store: NoteStore, patterns=("*.md", "*.txt")) -> IngestionReport:
    files: list[Path] = []
    for pattern in patterns:
        files.extend(sorted(source_dir.glob(pattern)))

    results = [ingest_file(path, store) for path in files]
    return IngestionReport(batch_id=new_id("batch"), results=results)
