from datetime import date
from pathlib import Path

from src.ingestion import NoteStore, ingest_directory, ingest_file
from src.models import IngestionStatus


def write(tmp_path: Path, name: str, content: str | bytes) -> Path:
    path = tmp_path / name
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


def test_ingest_directory_produces_one_note_per_file_with_hash_and_path(tmp_path):
    write(
        tmp_path,
        "a.md",
        "# Meeting: Standup\nDate: 2026-09-02\nAttendees: Priya Nair, Sam Okafor\n\n- [ ] Sam to do thing\n",
    )
    write(
        tmp_path,
        "b.md",
        "# Meeting: Another\nDate: 2026-09-03\nAttendees: Rahul Mehta\n\n- [ ] Rahul to do other thing\n",
    )

    store = NoteStore()
    report = ingest_directory(tmp_path, store)

    assert len(report.results) == 2
    for result in report.results:
        assert result.ingestion_status == IngestionStatus.PARSED
        note = store.get(result.note_id)
        assert note is not None
        assert note.content_hash
        assert note.source_path.endswith(Path(result.source_path).name)


def test_empty_file_is_marked_empty_and_does_not_raise(tmp_path):
    write(tmp_path, "empty.md", "")

    store = NoteStore()
    report = ingest_directory(tmp_path, store)

    assert report.counts == {"empty": 1}
    assert report.results[0].ingestion_status == IngestionStatus.EMPTY


def test_binary_file_is_marked_unreadable_and_batch_continues(tmp_path):
    write(tmp_path, "scratch.md", bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0xFF, 0xFE]))
    write(
        tmp_path,
        "good.md",
        "# Meeting: Standup\nDate: 2026-09-02\nAttendees: Priya Nair\n\n- [ ] Priya to do thing\n",
    )

    store = NoteStore()
    report = ingest_directory(tmp_path, store)

    statuses = {r.source_path: r.ingestion_status for r in report.results}
    assert any(s == IngestionStatus.UNREADABLE for s in statuses.values())
    assert any(s == IngestionStatus.PARSED for s in statuses.values())
    assert len(report.results) == 2


def test_file_with_full_header_is_parsed_with_complete_metadata(tmp_path):
    path = write(
        tmp_path,
        "kickoff.md",
        "# Meeting: Quote portal kickoff\n"
        "Date: 2026-09-01\n"
        "Attendees: Priya Nair, Rahul Mehta, Anita Desai, Sam Okafor\n\n"
        "## Action items\n- [ ] Priya to send the revised quote to Acme by Friday\n",
    )

    store = NoteStore()
    result = ingest_file(path, store)
    note = store.get(result.note_id)

    assert note.metadata_complete is True
    assert note.title == "Quote portal kickoff"
    assert note.meeting_date == date(2026, 9, 1)
    assert note.attendees == ["Priya Nair", "Rahul Mehta", "Anita Desai", "Sam Okafor"]


def test_file_missing_header_falls_back_to_file_mtime(tmp_path):
    path = write(tmp_path, "untitled.md", "- [ ] Sam to chase the vendor\n\nno header, no date, no attendees\n")

    store = NoteStore()
    result = ingest_file(path, store)
    note = store.get(result.note_id)

    assert note.metadata_complete is False
    assert note.meeting_date is not None
    assert note.date_source.value == "file_metadata"
    assert note.attendees == []


def test_reingesting_identical_content_is_idempotent(tmp_path):
    path = write(
        tmp_path,
        "standup.md",
        "# Meeting: Standup\nDate: 2026-09-02\nAttendees: Priya Nair\n\n- [ ] Priya to follow up\n",
    )

    store = NoteStore()
    first = ingest_file(path, store)
    second = ingest_file(path, store)

    assert first.note_id == second.note_id
    assert len(store.all()) == 1
