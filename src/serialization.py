from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date, datetime
from enum import Enum
from pathlib import Path

from src.ingestion import NoteStore
from src.models import (
    ActionItemOccurrence,
    ActionItemThread,
    Confidentiality,
    DateSource,
    DueDatePrecision,
    IngestionStatus,
    ItemStatus,
    Note,
    OwnerRef,
    OwnerResolution,
    OwnerRole,
    OwnerType,
    ReviewQueueEntry,
    ReviewReason,
    SurfaceForm,
)
from src.repository import ActionItemRepository


def _json_default(obj):
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    raise TypeError(f"Cannot serialize {type(obj)!r}")


def _parse_date(value):
    return date.fromisoformat(value) if value else None


def _owner_from_dict(d: dict) -> OwnerRef:
    return OwnerRef(
        role=OwnerRole(d["role"]),
        owner_type=OwnerType(d["owner_type"]),
        raw_token=d["raw_token"],
        person_id=d.get("person_id"),
        candidates=d.get("candidates", []),
    )


def _occurrence_from_dict(d: dict) -> ActionItemOccurrence:
    return ActionItemOccurrence(
        id=d["id"],
        thread_id=d["thread_id"],
        note_id=d["note_id"],
        raw_text=d["raw_text"],
        surface_form=SurfaceForm(d["surface_form"]),
        status_at_occurrence=ItemStatus(d["status_at_occurrence"]),
        meeting_date=_parse_date(d.get("meeting_date")),
        extraction_confidence=d.get("extraction_confidence", 1.0),
    )


def _thread_from_dict(d: dict) -> ActionItemThread:
    return ActionItemThread(
        id=d["id"],
        normalized_text=d["normalized_text"],
        owners=[_owner_from_dict(o) for o in d["owners"]],
        due_date=_parse_date(d.get("due_date")),
        due_date_precision=DueDatePrecision(d["due_date_precision"]) if d.get("due_date_precision") else None,
        due_date_raw_text=d.get("due_date_raw_text"),
        status=ItemStatus(d["status"]),
        confidentiality=Confidentiality(d["confidentiality"]),
        owner_resolution=OwnerResolution(d["owner_resolution"]),
        history=[_occurrence_from_dict(h) for h in d["history"]],
    )


def _review_entry_from_dict(d: dict) -> ReviewQueueEntry:
    return ReviewQueueEntry(
        id=d["id"],
        note_id=d["note_id"],
        raw_text=d["raw_text"],
        surrounding_context=d["surrounding_context"],
        reason=ReviewReason(d["reason"]),
        candidates=d.get("candidates", []),
        resolved=d.get("resolved", False),
        resolution=d.get("resolution"),
        thread_id=d.get("thread_id"),
    )


def _note_from_dict(d: dict) -> Note:
    return Note(
        id=d["id"],
        source_path=d["source_path"],
        content_hash=d["content_hash"],
        raw_content=d["raw_content"],
        title=d.get("title"),
        meeting_date=_parse_date(d.get("meeting_date")),
        date_source=DateSource(d["date_source"]) if d.get("date_source") else None,
        attendees=d.get("attendees", []),
        metadata_complete=d["metadata_complete"],
        ingestion_status=IngestionStatus(d["ingestion_status"]),
        likely_non_meeting=d.get("likely_non_meeting", False),
        confidentiality=Confidentiality(d["confidentiality"]),
        ingested_at=datetime.fromisoformat(d["ingested_at"]),
    )


def save_state(path: Path, note_store: NoteStore, repository: ActionItemRepository) -> None:
    payload = {
        "notes": [asdict(n) for n in note_store.all()],
        "threads": [asdict(t) for t in repository.threads.values()],
        "review_queue": [asdict(e) for e in repository.review_queue.values()],
    }
    path.write_text(json.dumps(payload, default=_json_default, indent=2), encoding="utf-8")


def load_state(path: Path) -> tuple[NoteStore, ActionItemRepository]:
    payload = json.loads(path.read_text(encoding="utf-8"))

    note_store = NoteStore()
    for note_dict in payload["notes"]:
        note_store.upsert(_note_from_dict(note_dict))

    threads = [_thread_from_dict(t) for t in payload["threads"]]
    review_queue = [_review_entry_from_dict(e) for e in payload["review_queue"]]
    repository = ActionItemRepository(threads, review_queue)

    return note_store, repository
