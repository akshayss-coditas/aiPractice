from __future__ import annotations

from datetime import date as Date
from typing import Optional

from src.models import (
    ActionItemThread,
    Confidentiality,
    ItemStatus,
    OwnerResolution,
    ReviewQueueEntry,
    ReviewReason,
)


class ActionItemRepository:
    def __init__(self, threads: list[ActionItemThread], review_queue: list[ReviewQueueEntry]):
        self.threads: dict[str, ActionItemThread] = {t.id: t for t in threads}
        self.review_queue: dict[str, ReviewQueueEntry] = {e.id: e for e in review_queue}

    def query_action_items(
        self,
        owner_person_id: Optional[str] = None,
        status: Optional[ItemStatus] = None,
        note_id: Optional[str] = None,
        overdue: Optional[bool] = None,
        today: Optional[Date] = None,
        include_restricted: bool = False,
    ) -> list[ActionItemThread]:
        results = []
        for thread in self.threads.values():
            if thread.confidentiality == Confidentiality.RESTRICTED and not include_restricted:
                continue
            if owner_person_id is not None and not any(o.person_id == owner_person_id for o in thread.owners):
                continue
            if status is not None and thread.status != status:
                continue
            if note_id is not None and not any(h.note_id == note_id for h in thread.history):
                continue
            if overdue:
                if thread.status == ItemStatus.DONE or thread.due_date is None:
                    continue
                reference_today = today or Date.today()
                if thread.due_date >= reference_today:
                    continue
            results.append(thread)
        return results

    def get_thread(self, thread_id: str, include_restricted: bool = False) -> Optional[ActionItemThread]:
        thread = self.threads.get(thread_id)
        if thread is None:
            return None
        if thread.confidentiality == Confidentiality.RESTRICTED and not include_restricted:
            return None
        return thread

    def list_review_queue(self, reason: Optional[ReviewReason] = None) -> list[ReviewQueueEntry]:
        entries = [e for e in self.review_queue.values() if not e.resolved]
        if reason is not None:
            entries = [e for e in entries if e.reason == reason]
        return entries

    def resolve_ambiguous_owner(self, entry_id: str, person_id: str) -> ReviewQueueEntry:
        entry = self.review_queue[entry_id]
        thread = self.threads[entry.thread_id]
        for owner_ref in thread.owners:
            if owner_ref.candidates:
                owner_ref.person_id = person_id
                owner_ref.candidates = []
        thread.owner_resolution = OwnerResolution.RESOLVED
        entry.resolved = True
        entry.resolution = {"resolution": "confirm_owner", "person_id": person_id}
        return entry

    def resolve_mark_decoy(self, entry_id: str) -> ReviewQueueEntry:
        entry = self.review_queue[entry_id]
        entry.resolved = True
        entry.resolution = {"resolution": "mark_decoy"}
        return entry

    def resolve_merge_thread(self, entry_id: str, into_thread_id: str) -> ReviewQueueEntry:
        entry = self.review_queue[entry_id]
        source_thread = self.threads.pop(entry.thread_id, None)
        target_thread = self.threads[into_thread_id]
        if source_thread is not None:
            target_thread.history.extend(source_thread.history)
            target_thread.history.sort(key=lambda h: h.meeting_date or Date.min)
            target_thread.status = target_thread.history[-1].status_at_occurrence
        entry.resolved = True
        entry.resolution = {"resolution": "merge_into_thread", "thread_id": into_thread_id}
        return entry
