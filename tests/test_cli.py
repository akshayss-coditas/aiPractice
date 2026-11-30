from pathlib import Path

from src.cli import main


def _notes_dir(tmp_path: Path) -> Path:
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "kickoff.md").write_text(
        "# Meeting: Quote portal kickoff\n"
        "Date: 2026-09-01\n"
        "Attendees: Priya Nair, Rahul Mehta\n\n"
        "- [ ] Priya to send the revised quote to Acme by Friday\n",
        encoding="utf-8",
    )
    (notes / "weekly.md").write_text(
        "# Meeting: Quote portal weekly\n"
        "Date: 2026-09-15\n"
        "Attendees: Priya Nair, Rahul Mehta\n\n"
        "- [x] Priya to send the revised quote to Acme\n"
        "- [ ] Rahul to fix the pagination bug\n",
        encoding="utf-8",
    )
    return notes


def test_cli_ingest_writes_state_file_and_reports_counts(tmp_path, capsys):
    notes = _notes_dir(tmp_path)
    state_file = tmp_path / "state.json"

    main(["--state-file", str(state_file), "ingest", str(notes)])

    assert state_file.exists()
    out = capsys.readouterr().out
    assert "Counts: {'parsed': 2}" in out
    assert "Built" in out


def test_cli_list_filters_by_status(tmp_path, capsys):
    notes = _notes_dir(tmp_path)
    state_file = tmp_path / "state.json"
    main(["--state-file", str(state_file), "ingest", str(notes)])
    capsys.readouterr()

    main(["--state-file", str(state_file), "list", "--status", "done"])
    out = capsys.readouterr().out

    assert "send the revised quote to acme" in out
    assert "pagination bug" not in out


def test_cli_review_queue_resolve_round_trip_persists(tmp_path, capsys):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "offsite.md").write_text(
        "# Meeting: Q4 offsite\n"
        "Date: 2026-09-30\n"
        "Attendees: Priya Nair, Priya Shah\n\n"
        "- [ ] Priya to own the hiring plan for the two QA roles\n",
        encoding="utf-8",
    )
    state_file = tmp_path / "state.json"
    main(["--state-file", str(state_file), "ingest", str(notes)])
    capsys.readouterr()

    main(["--state-file", str(state_file), "review-queue"])
    out = capsys.readouterr().out
    entry_id = out.splitlines()[0].split()[0]

    main(
        ["--state-file", str(state_file), "resolve", entry_id,
         "--resolution", "confirm_owner", "--person-id", "Priya Nair"]
    )
    capsys.readouterr()

    main(["--state-file", str(state_file), "review-queue"])
    out = capsys.readouterr().out
    assert "Review queue is empty." in out
