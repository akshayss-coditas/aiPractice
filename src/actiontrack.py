from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import date as Date
from pathlib import Path
from typing import Optional

from src.ingestion import NoteStore, ingest_directory
from src.models import ItemStatus, Note
from src.owners import parse_owner_expression
from src.pipeline import run_pipeline
from src.repository import ActionItemRepository
from src.serialization import load_state, save_state

DEFAULT_STATE_FILE = ".actiontrack_state.json"


@dataclass
class Item:
    id: str
    owner: str
    task: str
    due_date: Optional[Date]
    source_file: str
    status: str

    @property
    def is_overdue(self) -> bool:
        return self.status == "open" and self.due_date is not None and self.due_date < Date.today()


def _display_task(raw_text: str, due_raw_text: Optional[str]) -> str:
    owner_expr, rest = parse_owner_expression(raw_text)
    task = rest if owner_expr is not None else raw_text
    if due_raw_text:
        task = task.replace(due_raw_text, "")
    return task.strip(" -—,")


def _display_owner(owners) -> str:
    labels = []
    for owner in owners:
        if owner.person_id:
            labels.append(owner.person_id)
        elif owner.candidates:
            labels.append(f"{owner.raw_token}?")
        else:
            labels.append(owner.raw_token or owner.owner_type.value)
    return " & ".join(labels) if labels else "unassigned"


def _to_items(note_store: NoteStore, repository: ActionItemRepository) -> list[Item]:
    notes_by_id = {n.id: n for n in note_store.all()}
    items = []
    for thread in repository.threads.values():
        latest = thread.history[-1]
        source_note: Optional[Note] = notes_by_id.get(latest.note_id)
        items.append(
            Item(
                id=thread.id,
                owner=_display_owner(thread.owners),
                task=_display_task(latest.raw_text, thread.due_date_raw_text),
                due_date=thread.due_date,
                source_file=source_note.source_path if source_note else latest.note_id,
                status=thread.status.value,
            )
        )
    return items


def cmd_ingest(args: argparse.Namespace) -> None:
    state_file = Path(args.state_file)
    note_store = NoteStore()
    if state_file.exists() and not args.fresh:
        note_store, _ = load_state(state_file)

    report = ingest_directory(Path(args.folder), note_store)
    print(f"Parsed {report.counts.get('parsed', 0)} meeting note(s) from {args.folder}")
    for result in report.results:
        if result.ingestion_status.value != "parsed":
            print(f"  skipped ({result.ingestion_status.value}): {result.source_path}")

    parsed_notes = [n for n in note_store.all() if n.ingestion_status.value == "parsed"]
    pipeline_result = run_pipeline(parsed_notes)
    repository = ActionItemRepository(pipeline_result.threads, pipeline_result.review_queue)
    save_state(state_file, note_store, repository)

    items = _to_items(note_store, repository)
    print(f"Stored {len(items)} action item(s) (owner, task, due date, source file, status).")
    print(f"State saved to {state_file}")


def cmd_list(args: argparse.Namespace) -> None:
    if not Path(args.state_file).exists():
        raise SystemExit(f"No state file at {args.state_file}. Run `actiontrack ingest <folder>` first.")
    note_store, repository = load_state(Path(args.state_file))
    items = _to_items(note_store, repository)

    if args.owner:
        items = [i for i in items if args.owner.lower() in i.owner.lower()]
    if args.status == "open":
        items = [i for i in items if i.status == "open"]
    elif args.status == "done":
        items = [i for i in items if i.status == "done"]
    elif args.status == "overdue":
        items = [i for i in items if i.is_overdue]
    if args.due_before:
        cutoff = Date.fromisoformat(args.due_before)
        items = [i for i in items if i.due_date is not None and i.due_date < cutoff]

    if not items:
        print("No matching action items.")
        return

    for item in items:
        due = item.due_date.isoformat() if item.due_date else "-"
        overdue_flag = " OVERDUE" if item.is_overdue else ""
        print(f"[{item.status:4s}{overdue_flag}] {item.id}  {item.owner:20s}  due={due}  ({item.source_file})")
        print(f"        {item.task}")


def cmd_done(args: argparse.Namespace) -> None:
    state_file = Path(args.state_file)
    note_store, repository = load_state(state_file)
    thread = repository.threads.get(args.id)
    if thread is None:
        raise SystemExit(f"No action item with id {args.id}")
    thread.status = ItemStatus.DONE
    save_state(state_file, note_store, repository)
    print(f"Marked {args.id} as done.")


def cmd_followup(args: argparse.Namespace) -> None:
    if not Path(args.state_file).exists():
        raise SystemExit(f"No state file at {args.state_file}. Run `actiontrack ingest <folder>` first.")
    note_store, repository = load_state(Path(args.state_file))
    items = [i for i in _to_items(note_store, repository) if args.owner.lower() in i.owner.lower()]
    open_items = [i for i in items if i.status == "open"]

    if not open_items:
        print(f"No open or overdue action items for '{args.owner}'. No draft created.")
        return

    lines = [f"Hi {args.owner},", "", "Here's a status check on your open action items:", ""]
    for item in sorted(open_items, key=lambda i: (i.due_date is None, i.due_date or Date.max)):
        due = item.due_date.isoformat() if item.due_date else "no due date set"
        flag = " (OVERDUE)" if item.is_overdue else ""
        lines.append(f"- {item.task} — due {due}{flag} [{item.source_file}]")
    lines += ["", "Could you share a quick status update on these?", "", "Thanks!"]
    body = "\n".join(lines)
    subject = f"Action items follow-up: {args.owner}"

    draft = {"owner": args.owner, "subject": subject, "body": body, "item_count": len(open_items)}
    print(json.dumps(draft, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="actiontrack", description="Meeting-note action item tracker")
    parser.add_argument("--state-file", default=DEFAULT_STATE_FILE)
    sub = parser.add_subparsers(dest="command", required=True)

    p_ingest = sub.add_parser("ingest", help="Parse every .md meeting note in <folder>")
    p_ingest.add_argument("folder")
    p_ingest.add_argument("--fresh", action="store_true")
    p_ingest.set_defaults(func=cmd_ingest)

    p_list = sub.add_parser("list", help="List action items")
    p_list.add_argument("--owner")
    p_list.add_argument("--status", choices=["open", "done", "overdue"])
    p_list.add_argument("--due-before")
    p_list.set_defaults(func=cmd_list)

    p_done = sub.add_parser("done", help="Mark an action item as done")
    p_done.add_argument("id")
    p_done.set_defaults(func=cmd_done)

    p_followup = sub.add_parser(
        "followup", help="Build a per-owner follow-up draft (subject + body); never sends"
    )
    p_followup.add_argument("owner")
    p_followup.set_defaults(func=cmd_followup)

    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
