from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date as Date
from difflib import SequenceMatcher
from typing import Optional

from src.models import (
    ActionItemOccurrence,
    ActionItemThread,
    Confidentiality,
    DueDatePrecision,
    ItemStatus,
    OwnerRef,
    OwnerResolution,
    OwnerType,
    ReviewQueueEntry,
    ReviewReason,
    SurfaceForm,
    new_id,
)
from src.owners import parse_owner_expression

HIGH_SIMILARITY_THRESHOLD = 0.6
MEDIUM_SIMILARITY_THRESHOLD = 0.35

_PUNCT_RE = re.compile(r"[—–\-.,!?:;\"']")
_WS_RE = re.compile(r"\s+")


@dataclass
class OccurrenceInput:
    note_id: str
    meeting_date: Optional[Date]
    raw_text: str
    status: ItemStatus
    surface_form: SurfaceForm
    owners: list[OwnerRef]
    due_date: Optional[Date] = None
    due_date_precision: Optional[DueDatePrecision] = None
    due_date_raw_text: Optional[str] = None
    confidentiality: Confidentiality = Confidentiality.STANDARD
    confidence: float = 1.0


@dataclass
class ThreadingResult:
    threads: list[ActionItemThread]
    review_entries: list[ReviewQueueEntry] = field(default_factory=list)


def normalize_action_text(raw_text: str, due_raw_text: Optional[str] = None) -> str:
    _owner_expr, rest = parse_owner_expression(raw_text)
    text = rest if _owner_expr is not None else raw_text
    if due_raw_text:
        text = re.sub(re.escape(due_raw_text), "", text, flags=re.IGNORECASE)
    text = _PUNCT_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip().lower()
    return text


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def _owner_key(owners: list[OwnerRef]) -> Optional[str]:
    if len(owners) != 1:
        return None
    owner = owners[0]
    if owner.owner_type != OwnerType.PERSON:
        return None
    if owner.candidates or owner.person_id is None:
        return None
    return owner.person_id


def build_threads(occurrences: list[OccurrenceInput]) -> ThreadingResult:
    threads: list[ActionItemThread] = []
    thread_owner_keys: dict[str, Optional[str]] = {}
    thread_norm_text: dict[str, str] = {}
    review_entries: list[ReviewQueueEntry] = []

    ordered = sorted(
        occurrences, key=lambda o: o.meeting_date or Date.min
    )

    for occ in ordered:
        norm_text = normalize_action_text(occ.raw_text, occ.due_date_raw_text)
        owner_key = _owner_key(occ.owners)

        best_thread: Optional[ActionItemThread] = None
        best_ratio = 0.0
        if owner_key is not None:
            for thread in threads:
                if thread_owner_keys.get(thread.id) != owner_key:
                    continue
                ratio = _similarity(thread_norm_text[thread.id], norm_text)
                if ratio > best_ratio:
                    best_ratio = ratio
                    best_thread = thread

        occurrence_record = ActionItemOccurrence(
            id=new_id("occ"),
            thread_id="",
            note_id=occ.note_id,
            raw_text=occ.raw_text,
            surface_form=occ.surface_form,
            status_at_occurrence=occ.status,
            meeting_date=occ.meeting_date,
            extraction_confidence=occ.confidence,
        )

        if best_thread is not None and best_ratio >= HIGH_SIMILARITY_THRESHOLD:
            occurrence_record.thread_id = best_thread.id
            best_thread.history.append(occurrence_record)
            best_thread.status = occ.status
            if occ.due_date is not None:
                best_thread.due_date = occ.due_date
                best_thread.due_date_precision = occ.due_date_precision
                best_thread.due_date_raw_text = occ.due_date_raw_text
            if occ.confidentiality == Confidentiality.RESTRICTED:
                best_thread.confidentiality = Confidentiality.RESTRICTED
            thread_norm_text[best_thread.id] = norm_text
            continue

        new_thread = ActionItemThread(
            id=new_id("thread"),
            normalized_text=norm_text,
            owners=occ.owners,
            due_date=occ.due_date,
            due_date_precision=occ.due_date_precision,
            due_date_raw_text=occ.due_date_raw_text,
            status=occ.status,
            confidentiality=occ.confidentiality,
            owner_resolution=(
                OwnerResolution.AMBIGUOUS
                if any(o.candidates for o in occ.owners)
                else OwnerResolution.RESOLVED
                if owner_key is not None
                else OwnerResolution.UNRESOLVED
            ),
        )
        occurrence_record.thread_id = new_thread.id
        new_thread.history.append(occurrence_record)
        threads.append(new_thread)
        thread_owner_keys[new_thread.id] = owner_key
        thread_norm_text[new_thread.id] = norm_text

        if best_thread is not None and MEDIUM_SIMILARITY_THRESHOLD <= best_ratio < HIGH_SIMILARITY_THRESHOLD:
            review_entries.append(
                ReviewQueueEntry(
                    id=new_id("review"),
                    note_id=occ.note_id,
                    raw_text=occ.raw_text,
                    surrounding_context=f"Possible duplicate of thread {best_thread.id}: {best_thread.normalized_text!r}",
                    reason=ReviewReason.POSSIBLE_DUPLICATE,
                    candidates=[{"thread_id": best_thread.id}, {"thread_id": new_thread.id}],
                    thread_id=new_thread.id,
                )
            )

    return ThreadingResult(threads=threads, review_entries=review_entries)
