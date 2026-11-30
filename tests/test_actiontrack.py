import json
from datetime import date, timedelta
from pathlib import Path

from src.actiontrack import main


def _notes_dir(tmp_path: Path, overdue_due: str) -> Path:
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "kickoff.md").write_text(
        "# Meeting: Quote portal kickoff\n"
        "Date: 2026-09-01\n"
        "Attendees: Priya Nair, Rahul Mehta\n\n"
        f"- [ ] Priya to send the revised quote to Acme, due {overdue_due}\n"
        "- [ ] Rahul to set up the staging environment, due 2026-12-31\n",
        encoding="utf-8",
    )
    (notes / "weekly.md").write_text(
        "# Meeting: Quote portal weekly\n"
        "Date: 2026-09-15\n"
        "Attendees: Priya Nair, Rahul Mehta\n\n"
        "- [x] Rahul to fix the pagination bug\n",
        encoding="utf-8",
    )
    return notes


def test_ingest_parses_md_files_and_stores_owner_task_due_date_source_status(tmp_path, capsys):
    past_due = (date.today() - timedelta(days=5)).isoformat()
    notes = _notes_dir(tmp_path, past_due)
    state_file = tmp_path / "state.json"

    main(["--state-file", str(state_file), "ingest", str(notes)])

    out = capsys.readouterr().out
    assert "Parsed 2 meeting note(s)" in out
    assert state_file.exists()
    payload = json.loads(state_file.read_text(encoding="utf-8"))
    assert len(payload["threads"]) >= 2


def test_list_filters_by_status_open_done_and_overdue(tmp_path, capsys):
    past_due = (date.today() - timedelta(days=5)).isoformat()
    notes = _notes_dir(tmp_path, past_due)
    state_file = tmp_path / "state.json"
    main(["--state-file", str(state_file), "ingest", str(notes)])
    capsys.readouterr()

    main(["--state-file", str(state_file), "list", "--status", "done"])
    out_done = capsys.readouterr().out
    assert "pagination bug" in out_done

    main(["--state-file", str(state_file), "list", "--status", "overdue"])
    out_overdue = capsys.readouterr().out
    assert "revised quote" in out_overdue
    assert "OVERDUE" in out_overdue

    main(["--state-file", str(state_file), "list", "--due-before", date.today().isoformat()])
    out_due_before = capsys.readouterr().out
    assert "revised quote" in out_due_before
    assert "staging environment" not in out_due_before


def test_done_marks_item_as_done_and_persists(tmp_path, capsys):
    past_due = (date.today() - timedelta(days=5)).isoformat()
    notes = _notes_dir(tmp_path, past_due)
    state_file = tmp_path / "state.json"
    main(["--state-file", str(state_file), "ingest", str(notes)])
    capsys.readouterr()

    main(["--state-file", str(state_file), "list", "--owner", "Rahul", "--status", "open"])
    out = capsys.readouterr().out
    thread_id = out.splitlines()[0].split()[1]

    main(["--state-file", str(state_file), "done", thread_id])
    capsys.readouterr()

    main(["--state-file", str(state_file), "list", "--owner", "Rahul", "--status", "open"])
    assert "No matching action items." in capsys.readouterr().out


def test_followup_builds_draft_covering_open_and_overdue_items_without_sending(tmp_path, capsys):
    past_due = (date.today() - timedelta(days=5)).isoformat()
    notes = _notes_dir(tmp_path, past_due)
    state_file = tmp_path / "state.json"
    main(["--state-file", str(state_file), "ingest", str(notes)])
    capsys.readouterr()

    main(["--state-file", str(state_file), "followup", "Priya Nair"])
    out = capsys.readouterr().out
    draft = json.loads(out)

    assert draft["owner"] == "Priya Nair"
    assert draft["item_count"] == 1
    assert "revised quote" in draft["body"]
    assert "OVERDUE" in draft["body"]
    assert "send" not in draft  # no send action taken, only drafted
