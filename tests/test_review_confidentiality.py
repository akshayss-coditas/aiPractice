from datetime import date

from src.models import Confidentiality, IngestionStatus, ItemStatus, Note, ReviewReason
from src.pipeline import run_pipeline
from src.repository import ActionItemRepository


def make_note(note_id: str, raw_content: str, attendees: list[str], meeting_date=date(2026, 9, 1)) -> Note:
    return Note(
        id=note_id,
        source_path=f"{note_id}.md",
        content_hash=note_id,
        raw_content=raw_content,
        title="Test meeting",
        meeting_date=meeting_date,
        date_source=None,
        attendees=attendees,
        metadata_complete=True,
        ingestion_status=IngestionStatus.PARSED,
    )


def test_ambiguous_owner_item_appears_in_review_queue():
    note = make_note(
        "n-q4",
        "- [ ] Priya to own the hiring plan for the two QA roles\n",
        ["Priya Nair", "Priya Shah", "Rahul Mehta"],
    )
    result = run_pipeline([note])
    repo = ActionItemRepository(result.threads, result.review_queue)

    entries = repo.list_review_queue(reason=ReviewReason.AMBIGUOUS_OWNER)
    assert len(entries) == 1
    assert entries[0].thread_id is not None


def test_blockquote_decoy_appears_in_review_queue_with_context():
    note = make_note(
        "n-incident",
        "> Please make sure someone owns refunds this time.\n"
        "> - [ ] Karan to refund affected customers by Friday\n"
        "- [ ] Karan to refund affected customers\n",
        ["Karan Joshi"],
    )
    result = run_pipeline([note])
    repo = ActionItemRepository(result.threads, result.review_queue)

    entries = repo.list_review_queue(reason=ReviewReason.DECOY_CANDIDATE)
    assert len(entries) == 1
    assert "blockquote" in entries[0].surrounding_context.lower()


def test_low_confidence_thread_match_appears_as_possible_duplicate():
    note1 = make_note(
        "n1", "- [ ] Rahul to finish login screen by Wed\n", ["Rahul Mehta"], date(2026, 9, 1)
    )
    note2 = make_note(
        "n2", "- [ ] Rahul to update the login screen styling\n", ["Rahul Mehta"], date(2026, 9, 8)
    )
    result = run_pipeline([note1, note2])
    repo = ActionItemRepository(result.threads, result.review_queue)

    entries = repo.list_review_queue(reason=ReviewReason.POSSIBLE_DUPLICATE)
    assert len(entries) == 1


def test_resolving_ambiguous_owner_updates_thread_and_removes_from_queue():
    note = make_note(
        "n-q4",
        "- [ ] Priya to own the hiring plan for the two QA roles\n",
        ["Priya Nair", "Priya Shah"],
    )
    result = run_pipeline([note])
    repo = ActionItemRepository(result.threads, result.review_queue)

    entry = repo.list_review_queue(reason=ReviewReason.AMBIGUOUS_OWNER)[0]
    repo.resolve_ambiguous_owner(entry.id, person_id="Priya Nair")

    assert repo.review_queue[entry.id].resolved is True
    assert repo.list_review_queue(reason=ReviewReason.AMBIGUOUS_OWNER) == []
    thread = repo.threads[entry.thread_id]
    assert thread.owners[0].person_id == "Priya Nair"
    assert thread.owners[0].candidates == []


def test_restricted_note_confidentiality_inherited_and_filtered_from_unauthorized_queries():
    note = make_note(
        "n-security",
        "Everyone agreed the pen-test findings should not be shared outside this group.\n"
        "- [ ] Sam to enable MFA on all admin accounts by 2026-10-16\n",
        ["Sam Okafor"],
        date(2026, 10, 9),
    )
    result = run_pipeline([note])
    repo = ActionItemRepository(result.threads, result.review_queue)

    assert len(result.threads) == 1
    assert result.threads[0].confidentiality == Confidentiality.RESTRICTED

    unauthorized_results = repo.query_action_items()
    assert unauthorized_results == []

    authorized_results = repo.query_action_items(include_restricted=True)
    assert len(authorized_results) == 1
