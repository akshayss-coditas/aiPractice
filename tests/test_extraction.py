from src.extraction import extract_candidates
from src.models import IngestionStatus, ItemStatus, Note, SurfaceForm


def make_note(raw_content: str) -> Note:
    return Note(
        id="n-test",
        source_path="test.md",
        content_hash="hash",
        raw_content=raw_content,
        title="Test",
        meeting_date=None,
        date_source=None,
        attendees=[],
        metadata_complete=False,
        ingestion_status=IngestionStatus.PARSED,
    )


def test_bullet_variants_and_nesting_extracted_as_open_candidates():
    note = make_note(
        "- [ ] Meera to finalise the Q4 sales targets by Oct 3rd\n"
        "  - [ ] Karan to validate targets against the budget by Oct 5th\n"
        "* [ ] Lena to run the customer survey, results due 15 October\n"
        "+ [ ] Sam to propose the on-call rotation by mid-October\n"
    )
    candidates, _ = extract_candidates(note)

    assert len(candidates) == 4
    assert all(c.surface_form == SurfaceForm.CHECKBOX for c in candidates)
    assert all(c.status == ItemStatus.OPEN for c in candidates)
    assert "Meera to finalise the Q4 sales targets by Oct 3rd" in candidates[0].raw_text


def test_checked_items_extracted_as_done_any_case():
    note = make_note("- [x] Rahul to set up the staging environment\n- [X] Karan to revoke access\n")
    candidates, _ = extract_candidates(note)

    assert len(candidates) == 2
    assert all(c.status == ItemStatus.DONE for c in candidates)


def test_table_with_owner_action_due_header_extracts_one_candidate_per_row():
    note = make_note(
        "| Owner | Action | Due |\n"
        "|-------|--------|-----|\n"
        "| Anita | Refresh the brand kit | 2026-10-09 |\n"
    )
    candidates, _ = extract_candidates(note)

    assert len(candidates) == 1
    item = candidates[0]
    assert item.surface_form == SurfaceForm.TABLE_ROW
    assert item.raw_text == "Refresh the brand kit"
    assert item.owner_tokens == ["Anita"]
    assert item.due_text == "2026-10-09"


def test_action_prefix_prose_line_extracted_as_candidate():
    note = make_note("ACTION: Karan to circulate the offsite summary tomorrow\n")
    candidates, _ = extract_candidates(note)

    assert len(candidates) == 1
    assert candidates[0].surface_form == SurfaceForm.ACTION_PREFIX
    assert candidates[0].raw_text == "Karan to circulate the offsite summary tomorrow"


def test_candidates_in_code_fence_or_comment_are_excluded_entirely():
    note = make_note(
        "```\n"
        "# example from the auditor's template\n"
        "- [ ] Owner to remediate finding by <date>\n"
        "```\n"
        "<!-- - [ ] Sam to buy hardware tokens for everyone by Friday (cut from the agenda, not agreed) -->\n"
        "- [ ] Rahul to patch the outdated express dependency by Monday\n"
    )
    candidates, decoys = extract_candidates(note)

    assert len(candidates) == 1
    assert candidates[0].raw_text == "Rahul to patch the outdated express dependency by Monday"
    assert decoys == []


def test_candidates_in_blockquote_are_excluded_from_main_set_and_captured_as_decoys():
    note = make_note(
        "> Please make sure someone owns refunds this time.\n"
        "> - [ ] Karan to refund affected customers by Friday\n"
        "- [ ] Karan to refund affected customers\n"
    )
    candidates, decoys = extract_candidates(note)

    assert len(candidates) == 1
    assert candidates[0].raw_text == "Karan to refund affected customers"
    assert len(decoys) == 1
    assert "Karan to refund affected customers by Friday" in decoys[0].raw_text
