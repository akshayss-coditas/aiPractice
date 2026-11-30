from datetime import date

from src.models import ItemStatus, OwnerRef, OwnerRole, OwnerType, SurfaceForm
from src.threading_ import OccurrenceInput, ReviewReason, build_threads


def owner(person_id: str) -> OwnerRef:
    return OwnerRef(role=OwnerRole.PRIMARY, owner_type=OwnerType.PERSON, raw_token=person_id, person_id=person_id)


def test_same_owner_and_similar_text_across_notes_merge_into_one_thread():
    occurrences = [
        OccurrenceInput(
            note_id="n-kickoff",
            meeting_date=date(2026, 9, 1),
            raw_text="Priya to send the revised quote to Acme by Friday",
            status=ItemStatus.OPEN,
            surface_form=SurfaceForm.CHECKBOX,
            owners=[owner("Priya Nair")],
        ),
        OccurrenceInput(
            note_id="n-weekly-1",
            meeting_date=date(2026, 9, 8),
            raw_text="Priya N. to send revised quote to Acme — by Friday",
            status=ItemStatus.OPEN,
            surface_form=SurfaceForm.CHECKBOX,
            owners=[owner("Priya Nair")],
        ),
        OccurrenceInput(
            note_id="n-weekly-2",
            meeting_date=date(2026, 9, 15),
            raw_text="Priya to send the revised quote to Acme",
            status=ItemStatus.DONE,
            surface_form=SurfaceForm.CHECKBOX,
            owners=[owner("Priya Nair")],
        ),
    ]

    result = build_threads(occurrences)

    assert len(result.threads) == 1
    thread = result.threads[0]
    assert len(thread.history) == 3
    assert thread.status == ItemStatus.DONE


def test_thread_status_follows_latest_occurrence_open_to_done():
    occurrences = [
        OccurrenceInput(
            note_id="n1", meeting_date=date(2026, 9, 1), raw_text="Rahul to set up the staging environment",
            status=ItemStatus.OPEN, surface_form=SurfaceForm.CHECKBOX, owners=[owner("Rahul Mehta")],
        ),
        OccurrenceInput(
            note_id="n2", meeting_date=date(2026, 9, 8), raw_text="Rahul to set up the staging environment",
            status=ItemStatus.DONE, surface_form=SurfaceForm.CHECKBOX, owners=[owner("Rahul Mehta")],
        ),
    ]

    result = build_threads(occurrences)

    assert len(result.threads) == 1
    assert result.threads[0].status == ItemStatus.DONE


def test_below_threshold_similarity_routes_to_review_as_possible_duplicate_without_merging():
    occurrences = [
        OccurrenceInput(
            note_id="n1", meeting_date=date(2026, 9, 1), raw_text="Rahul to finish login screen by Wed",
            status=ItemStatus.OPEN, surface_form=SurfaceForm.CHECKBOX, owners=[owner("Rahul Mehta")],
        ),
        OccurrenceInput(
            note_id="n2", meeting_date=date(2026, 9, 8), raw_text="Rahul to update the login screen styling",
            status=ItemStatus.OPEN, surface_form=SurfaceForm.CHECKBOX, owners=[owner("Rahul Mehta")],
        ),
    ]

    result = build_threads(occurrences)

    assert len(result.threads) == 2
    assert len(result.review_entries) == 1
    assert result.review_entries[0].reason == ReviewReason.POSSIBLE_DUPLICATE


def test_thread_history_is_ordered_with_note_date_status_and_raw_text():
    occurrences = [
        OccurrenceInput(
            note_id="n1", meeting_date=date(2026, 9, 15), raw_text="Anita to share updated wireframes by Thursday",
            status=ItemStatus.OPEN, surface_form=SurfaceForm.CHECKBOX, owners=[owner("Anita Desai")],
        ),
        OccurrenceInput(
            note_id="n0", meeting_date=date(2026, 9, 1), raw_text="Anita to share first wireframes by Thursday",
            status=ItemStatus.OPEN, surface_form=SurfaceForm.CHECKBOX, owners=[owner("Anita Desai")],
        ),
    ]

    result = build_threads(occurrences)

    thread = result.threads[0]
    history_note_ids = [h.note_id for h in thread.history]
    assert history_note_ids == ["n0", "n1"]
    assert [h.meeting_date for h in thread.history] == [date(2026, 9, 1), date(2026, 9, 15)]


def test_unrelated_items_for_same_owner_never_merge():
    occurrences = [
        OccurrenceInput(
            note_id="n1", meeting_date=date(2026, 9, 15), raw_text="Rahul to fix the pagination bug",
            status=ItemStatus.OPEN, surface_form=SurfaceForm.CHECKBOX, owners=[owner("Rahul Mehta")],
        ),
        OccurrenceInput(
            note_id="n2", meeting_date=date(2026, 9, 29), raw_text="Rahul to patch the outdated express dependency",
            status=ItemStatus.OPEN, surface_form=SurfaceForm.CHECKBOX, owners=[owner("Rahul Mehta")],
        ),
    ]

    result = build_threads(occurrences)

    assert len(result.threads) == 2
    assert result.threads[0].id != result.threads[1].id
