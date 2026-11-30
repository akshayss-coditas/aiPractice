from __future__ import annotations

import argparse
from pathlib import Path

from src.ingestion import NoteStore, ingest_directory
from src.models import ItemStatus, ReviewReason
from src.pipeline import run_pipeline
from src.repository import ActionItemRepository
from src.serialization import load_state, save_state

DEFAULT_STATE_FILE = ".action_items_state.json"


def _load_repo(state_file: Path) -> ActionItemRepository:
    if not state_file.exists():
        raise SystemExit(f"No state file at {state_file}. Run `ingest` first.")
    _, repository = load_state(state_file)
    return repository


def cmd_ingest(args: argparse.Namespace) -> None:
    state_file = Path(args.state_file)
    note_store = NoteStore()
    if state_file.exists() and not args.fresh:
        note_store, _ = load_state(state_file)

    report = ingest_directory(Path(args.source_dir), note_store)
    print(f"Ingested batch {report.batch_id}")
    for result in report.results:
        print(f"  {result.ingestion_status.value:12s} {result.source_path}")
    print(f"Counts: {report.counts}")

    parsed_notes = [n for n in note_store.all() if n.ingestion_status.value == "parsed"]
    pipeline_result = run_pipeline(parsed_notes)
    repository = ActionItemRepository(pipeline_result.threads, pipeline_result.review_queue)

    save_state(state_file, note_store, repository)
    print(
        f"\nBuilt {len(pipeline_result.threads)} action-item threads, "
        f"{len(pipeline_result.review_queue)} review-queue entries."
    )
    print(f"State saved to {state_file}")


def cmd_list(args: argparse.Namespace) -> None:
    repository = _load_repo(Path(args.state_file))
    status = ItemStatus(args.status) if args.status else None
    threads = repository.query_action_items(
        owner_person_id=args.owner,
        status=status,
        overdue=args.overdue,
        include_restricted=args.include_restricted,
    )
    if not threads:
        print("No matching action items.")
        return

    for thread in threads:
        owners = ", ".join(o.person_id or f"{o.raw_token} (unresolved)" for o in thread.owners) or "-"
        due = thread.due_date.isoformat() if thread.due_date else "-"
        flag = " [RESTRICTED]" if thread.confidentiality.value == "restricted" else ""
        print(f"[{thread.status.value:4s}] {thread.id}  owner={owners}  due={due}{flag}")
        print(f"        {thread.normalized_text}")


def cmd_show(args: argparse.Namespace) -> None:
    repository = _load_repo(Path(args.state_file))
    thread = repository.get_thread(args.thread_id, include_restricted=True)
    if thread is None:
        raise SystemExit(f"No thread with id {args.thread_id}")

    print(f"Thread {thread.id} — status={thread.status.value}")
    print(f"Text: {thread.normalized_text}")
    precision = thread.due_date_precision.value if thread.due_date_precision else "n/a"
    print(f"Due: {thread.due_date} ({precision})")
    print("Owners:")
    for owner in thread.owners:
        if owner.person_id:
            label = owner.person_id
        elif owner.candidates:
            label = f"AMBIGUOUS: {', '.join(owner.candidates)}"
        else:
            label = f"{owner.raw_token} (unresolved)"
        print(f"  - [{owner.role.value}] {label}")
    print("History:")
    for occurrence in thread.history:
        print(f"  - {occurrence.meeting_date} [{occurrence.status_at_occurrence.value}] "
              f"({occurrence.note_id}): {occurrence.raw_text}")


def cmd_review_queue(args: argparse.Namespace) -> None:
    repository = _load_repo(Path(args.state_file))
    reason = ReviewReason(args.reason) if args.reason else None
    entries = repository.list_review_queue(reason=reason)
    if not entries:
        print("Review queue is empty.")
        return
    for entry in entries:
        print(f"{entry.id}  [{entry.reason.value}]  note={entry.note_id}")
        print(f"   {entry.raw_text}")
        print(f"   {entry.surrounding_context}")


def cmd_resolve(args: argparse.Namespace) -> None:
    state_file = Path(args.state_file)
    note_store, repository = load_state(state_file)

    if args.resolution == "confirm_owner":
        entry = repository.resolve_ambiguous_owner(args.entry_id, args.person_id)
    elif args.resolution == "mark_decoy":
        entry = repository.resolve_mark_decoy(args.entry_id)
    elif args.resolution == "merge_into_thread":
        entry = repository.resolve_merge_thread(args.entry_id, args.thread_id)
    else:
        raise SystemExit(f"Unknown resolution: {args.resolution}")

    save_state(state_file, note_store, repository)
    print(f"Resolved {entry.id}: {entry.resolution}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="action-items", description="Action Item Extraction & Tracking CLI")
    parser.add_argument("--state-file", default=DEFAULT_STATE_FILE, help="Path to the JSON state snapshot")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ingest = sub.add_parser("ingest", help="Ingest a directory of note files")
    p_ingest.add_argument("source_dir")
    p_ingest.add_argument("--fresh", action="store_true", help="Discard existing state instead of merging into it")
    p_ingest.set_defaults(func=cmd_ingest)

    p_list = sub.add_parser("list", help="List action items")
    p_list.add_argument("--owner", help="Filter by resolved person id (canonical attendee name)")
    p_list.add_argument("--status", choices=["open", "done"])
    p_list.add_argument("--overdue", action="store_true")
    p_list.add_argument("--include-restricted", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_show = sub.add_parser("show", help="Show full detail and cross-meeting history for one thread")
    p_show.add_argument("thread_id")
    p_show.set_defaults(func=cmd_show)

    p_queue = sub.add_parser("review-queue", help="List unresolved review-queue entries")
    p_queue.add_argument("--reason", choices=[r.value for r in ReviewReason])
    p_queue.set_defaults(func=cmd_review_queue)

    p_resolve = sub.add_parser("resolve", help="Resolve a review-queue entry")
    p_resolve.add_argument("entry_id")
    p_resolve.add_argument(
        "--resolution", required=True, choices=["confirm_owner", "mark_decoy", "merge_into_thread"]
    )
    p_resolve.add_argument("--person-id", help="Required for --resolution confirm_owner")
    p_resolve.add_argument("--thread-id", help="Required for --resolution merge_into_thread")
    p_resolve.set_defaults(func=cmd_resolve)

    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
