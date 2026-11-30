from __future__ import annotations

from dataclasses import dataclass, field

from src.confidentiality import detect_confidentiality
from src.dates import NormalizedDueDate, normalize_due_date
from src.extraction import extract_candidates
from src.models import Note, OwnerResolution, ReviewQueueEntry, ReviewReason, new_id
from src.owners import overall_owner_resolution, resolve_owners_for_candidate
from src.threading_ import ActionItemThread, OccurrenceInput, build_threads


@dataclass
class PipelineResult:
    threads: list[ActionItemThread]
    review_queue: list[ReviewQueueEntry] = field(default_factory=list)


def run_pipeline(notes: list[Note]) -> PipelineResult:
    occurrence_inputs: list[OccurrenceInput] = []
    review_entries: list[ReviewQueueEntry] = []
    ambiguous_keys: list[tuple[str, str, ReviewQueueEntry]] = []

    for note in notes:
        confidentiality = detect_confidentiality(note.raw_content)
        candidates, decoys = extract_candidates(note)

        for decoy in decoys:
            review_entries.append(
                ReviewQueueEntry(
                    id=new_id("review"),
                    note_id=note.id,
                    raw_text=decoy.raw_text,
                    surrounding_context=decoy.reason_detail,
                    reason=ReviewReason.DECOY_CANDIDATE,
                )
            )

        for candidate in candidates:
            owners = resolve_owners_for_candidate(candidate, note.attendees)
            resolution = overall_owner_resolution(owners)

            due_source = candidate.due_text if candidate.due_text else candidate.raw_text
            due_result: NormalizedDueDate = (
                normalize_due_date(due_source, note.meeting_date)
                if note.meeting_date is not None
                else NormalizedDueDate(None, None, None)
            )

            occurrence_inputs.append(
                OccurrenceInput(
                    note_id=note.id,
                    meeting_date=note.meeting_date,
                    raw_text=candidate.raw_text,
                    status=candidate.status,
                    surface_form=candidate.surface_form,
                    owners=owners,
                    due_date=due_result.due_date,
                    due_date_precision=due_result.precision,
                    due_date_raw_text=due_result.raw_text,
                    confidentiality=confidentiality,
                )
            )

            if resolution == OwnerResolution.AMBIGUOUS:
                ambiguous_owner = next(o for o in owners if o.candidates)
                entry = ReviewQueueEntry(
                    id=new_id("review"),
                    note_id=note.id,
                    raw_text=candidate.raw_text,
                    surrounding_context=(
                        f"Ambiguous owner '{ambiguous_owner.raw_token}' matches: "
                        f"{', '.join(ambiguous_owner.candidates)}"
                    ),
                    reason=ReviewReason.AMBIGUOUS_OWNER,
                    candidates=[{"person_id": c} for c in ambiguous_owner.candidates],
                )
                review_entries.append(entry)
                ambiguous_keys.append((note.id, candidate.raw_text, entry))

    threading_result = build_threads(occurrence_inputs)
    review_entries.extend(threading_result.review_entries)

    occurrence_thread_id = {
        (occ.note_id, occ.raw_text): thread.id for thread in threading_result.threads for occ in thread.history
    }
    for note_id, raw_text, entry in ambiguous_keys:
        entry.thread_id = occurrence_thread_id.get((note_id, raw_text))

    return PipelineResult(threads=threading_result.threads, review_queue=review_entries)
