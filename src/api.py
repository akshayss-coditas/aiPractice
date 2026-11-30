from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from src.ingestion import NoteStore, ingest_directory
from src.models import IngestionStatus, ItemStatus, ReviewReason
from src.pipeline import run_pipeline
from src.repository import ActionItemRepository

app = FastAPI(title="Action Item Extraction & Tracking")


class AppState:
    def __init__(self) -> None:
        self.note_store = NoteStore()
        self.repository = ActionItemRepository([], [])


state = AppState()


def reset_state() -> None:
    state.note_store = NoteStore()
    state.repository = ActionItemRepository([], [])


def _error(status_code: int, code: str, message: str):
    raise HTTPException(status_code=status_code, detail={"error": {"code": code, "message": message}})


def _serialize_note(note) -> dict:
    return {
        "id": note.id,
        "source_path": note.source_path,
        "title": note.title,
        "meeting_date": note.meeting_date.isoformat() if note.meeting_date else None,
        "attendees": note.attendees,
        "metadata_complete": note.metadata_complete,
        "ingestion_status": note.ingestion_status.value,
        "confidentiality": note.confidentiality.value,
    }


def _serialize_owner(owner) -> dict:
    return {
        "role": owner.role.value,
        "owner_type": owner.owner_type.value,
        "raw_token": owner.raw_token,
        "person_id": owner.person_id,
        "candidates": owner.candidates,
    }


def _serialize_occurrence(occurrence) -> dict:
    return {
        "note_id": occurrence.note_id,
        "meeting_date": occurrence.meeting_date.isoformat() if occurrence.meeting_date else None,
        "status": occurrence.status_at_occurrence.value,
        "raw_text": occurrence.raw_text,
    }


def _serialize_thread(thread) -> dict:
    return {
        "thread_id": thread.id,
        "normalized_text": thread.normalized_text,
        "owners": [_serialize_owner(o) for o in thread.owners],
        "due_date": thread.due_date.isoformat() if thread.due_date else None,
        "due_date_precision": thread.due_date_precision.value if thread.due_date_precision else None,
        "status": thread.status.value,
        "confidentiality": thread.confidentiality.value,
        "history_count": len(thread.history),
    }


def _serialize_thread_detail(thread) -> dict:
    data = _serialize_thread(thread)
    data["history"] = [_serialize_occurrence(o) for o in thread.history]
    return data


def _serialize_review_entry(entry) -> dict:
    return {
        "id": entry.id,
        "note_id": entry.note_id,
        "raw_text": entry.raw_text,
        "surrounding_context": entry.surrounding_context,
        "reason": entry.reason.value,
        "candidates": entry.candidates,
        "thread_id": entry.thread_id,
    }


class IngestRequest(BaseModel):
    source_dir: str


@app.post("/notes/ingest")
def ingest(req: IngestRequest):
    source_dir = Path(req.source_dir)
    if not source_dir.exists():
        _error(400, "invalid_source", "source_dir does not exist")

    report = ingest_directory(source_dir, state.note_store)
    parsed_notes = [n for n in state.note_store.all() if n.ingestion_status == IngestionStatus.PARSED]
    pipeline_result = run_pipeline(parsed_notes)
    state.repository = ActionItemRepository(pipeline_result.threads, pipeline_result.review_queue)

    return {
        "batch_id": report.batch_id,
        "results": [
            {"source_path": r.source_path, "note_id": r.note_id, "ingestion_status": r.ingestion_status.value}
            for r in report.results
        ],
        "counts": report.counts,
    }


@app.get("/notes/{note_id}")
def get_note(note_id: str):
    note = state.note_store.get(note_id)
    if note is None:
        _error(404, "not_found", "note not found")
    return _serialize_note(note)


@app.get("/action-items")
def list_action_items(
    owner: Optional[str] = None,
    status: Optional[str] = None,
    overdue: Optional[bool] = None,
    note_id: Optional[str] = None,
    include_review_queue: bool = False,
):
    status_enum = ItemStatus(status) if status else None
    threads = state.repository.query_action_items(
        owner_person_id=owner, status=status_enum, note_id=note_id, overdue=overdue
    )
    response = {"items": [_serialize_thread(t) for t in threads]}
    if include_review_queue:
        response["review_queue"] = [_serialize_review_entry(e) for e in state.repository.list_review_queue()]
    return response


@app.get("/action-items/{thread_id}")
def get_action_item(thread_id: str):
    thread = state.repository.get_thread(thread_id)
    if thread is None:
        _error(404, "not_found", "thread not found")
    return _serialize_thread_detail(thread)


class PatchActionItemRequest(BaseModel):
    status: Optional[str] = None


@app.patch("/action-items/{thread_id}")
def patch_action_item(thread_id: str, body: PatchActionItemRequest):
    thread = state.repository.threads.get(thread_id)
    if thread is None:
        _error(404, "not_found", "thread not found")
    if body.status is not None:
        thread.status = ItemStatus(body.status)
    return _serialize_thread_detail(thread)


@app.get("/review-queue")
def get_review_queue(reason: Optional[str] = None):
    reason_enum = ReviewReason(reason) if reason else None
    entries = state.repository.list_review_queue(reason=reason_enum)
    return {"entries": [_serialize_review_entry(e) for e in entries]}


class ResolveRequest(BaseModel):
    resolution: str
    person_id: Optional[str] = None
    thread_id: Optional[str] = None


@app.post("/review-queue/{entry_id}/resolve")
def resolve_review_entry(entry_id: str, body: ResolveRequest):
    if entry_id not in state.repository.review_queue:
        _error(404, "not_found", "review queue entry not found")

    if body.resolution == "confirm_owner":
        entry = state.repository.resolve_ambiguous_owner(entry_id, body.person_id)
    elif body.resolution == "mark_decoy":
        entry = state.repository.resolve_mark_decoy(entry_id)
    elif body.resolution == "merge_into_thread":
        entry = state.repository.resolve_merge_thread(entry_id, body.thread_id)
    else:
        _error(400, "invalid_resolution", f"unknown resolution '{body.resolution}'")

    return _serialize_review_entry(entry)
