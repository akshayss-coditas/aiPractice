# Tasks: Action Item Extraction & Tracking

Derived from `spec.md`. Each task is independently testable and builds on
the previous one. Status is updated as implementation proceeds.

## Task 1 — Note ingestion ✅ (6/6 tests passing — tests/test_ingestion.py)
- [x] Ingesting a directory produces one `Note` per file with `content_hash`, `source_path`.
- [x] Empty file → `ingestion_status="empty"`, no error raised, batch continues.
- [x] Non-UTF-8/binary file → `ingestion_status="unreadable"`, batch continues.
- [x] File with `# Meeting:` / `Date:` / `Attendees:` header → title/meeting_date/attendees parsed, `metadata_complete=true`.
- [x] File missing header → `metadata_complete=false`, `meeting_date` falls back to file mtime.
- [x] Re-ingesting identical content (same hash + path) is idempotent — no duplicate `Note`.

## Task 2 — Markdown line context classification ✅ (6/6 tests passing — tests/test_line_context.py)
- [x] Lines inside fenced code blocks (```` ``` ````) are tagged `code_fence` context.
- [x] Lines inside `<!-- -->` HTML comments (including multi-line) are tagged `comment` context.
- [x] Lines starting with `>` are tagged `blockquote` context.
- [x] Lines outside all of the above are tagged `plain` context.
- [x] Boundary cases (fence open/close on same scan, nested indentation) classified correctly.

## Task 3 — Action item candidate extraction ✅ (6/6 tests passing — tests/test_extraction.py)
- [x] `- [ ]` / `* [ ]` / `+ [ ]` (incl. nested/indented) → candidate, `status=open`.
- [x] `- [x]` (any case) → candidate, `status=done`.
- [x] Markdown table with Owner/Action/Due header (order/case independent) → one candidate per row.
- [x] `ACTION:` / `ACTION -` prose line → candidate.
- [x] Candidates in `code_fence` or `comment` context → excluded entirely (not even reviewed).
- [x] Candidates in `blockquote` context → excluded from main set, captured as `decoy_candidate`.

## Task 4 — Owner resolution ✅ (7/7 tests passing — tests/test_owners.py)
- [x] Owner token matching exactly one attendee → resolved to canonical person.
- [x] Owner token matching multiple attendees → `owner_resolution="ambiguous"`, candidates listed, routed to review.
- [x] Multi-owner text ("A & B", "A (with B)") → multiple owners with `primary`/`co-owner` roles.
- [x] "Everyone" / "TBD" / no owner → `owner_type` = `group` / `unassigned`.
- [x] `@mention` token resolved the same way as a plain name.

## Task 5 — Due date normalization ✅ (6/6 tests passing — tests/test_dates.py)
- [x] Explicit calendar date → ISO `due_date`, `due_date_precision="exact"`.
- [x] Relative date ("by Friday") resolved relative to **meeting_date**, not today.
- [x] "EOD tomorrow" style resolved relative to meeting_date.
- [x] Fuzzy date ("mid-October") → `due_date_precision="approximate"`, raw text preserved.
- [x] No due-date text → `due_date=None`, not an error.

## Task 6 — Cross-meeting threading / dedup ✅ (5/5 tests passing — tests/test_threading.py)
- [x] Same owner + highly similar text across notes → merged into one `ActionItemThread`.
- [x] Thread `status` reflects the latest occurrence (open→done transition works).
- [x] Below-threshold similarity → routed to review queue as `possible_duplicate`, not auto-merged.
- [x] Thread history returns ordered `(note_id, meeting_date, status, raw_text)` entries.
- [x] Unrelated items (different owner/text) never merge.

## Task 7 — Review queue & confidentiality ✅ (5/5 tests passing — tests/test_review_confidentiality.py)
- [x] Ambiguous-owner items appear in the queue with `reason="ambiguous_owner"`.
- [x] Blockquote decoys appear with `reason="decoy_candidate"` and context.
- [x] Low-confidence thread matches appear with `reason="possible_duplicate"`.
- [x] Resolving a queue entry updates the underlying record and removes it from the queue.
- [x] A note with a confidentiality statement → `confidentiality="restricted"` inherited by its items.
- [x] Restricted items are silently filtered from unauthorized queries (no error, no leak).

## Task 8 — REST API (FastAPI) ✅ (6/6 tests passing — tests/test_api.py)
- [x] `POST /notes/ingest` ingests a `source_dir`, returns per-file results + counts.
- [x] `GET /notes/{note_id}` returns note + its occurrences.
- [x] `GET /action-items` supports `owner`/`status`/`overdue`/`note_id` filters.
- [x] `GET /action-items/{thread_id}` returns full thread with history.
- [x] `PATCH /action-items/{thread_id}` updates status/owner.
- [x] `GET /review-queue` + `POST /review-queue/{id}/resolve` work end-to-end.

## Task 9 — CLI ✅ (3/3 tests passing — tests/test_cli.py)
- [x] `ingest <source_dir>` prints per-file results + counts and persists state to a JSON snapshot.
- [x] `list --status/--owner/--overdue` filters action items from the persisted state.
- [x] `show <thread_id>` prints full owner + cross-meeting history detail.
- [x] `review-queue [--reason]` lists unresolved entries from the persisted state.
- [x] `resolve <entry_id> --resolution ...` mutates state and persists the change (round-trip verified).

---
**All 9 tasks complete — 50/50 tests passing.** Run: `pytest -q` (from the project root, with `.venv` activated).

CLI usage:
```
python -m src.cli ingest notes/               # ingest + build threads, saves .action_items_state.json
python -m src.cli list --status open
python -m src.cli show <thread_id>
python -m src.cli review-queue --reason ambiguous_owner
python -m src.cli resolve <entry_id> --resolution confirm_owner --person-id "Priya Nair"
```
