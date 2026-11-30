# Spec: Action Item Extraction & Tracking

- **Status:** Draft for review
- **Author:** Akshay Shirsath (via Claude Code)
- **Last updated:** 2026-11-30

## 1. Summary

Ingest free-form meeting notes (Markdown/plain text) and extract a reliable,
deduplicated, queryable set of **action items** — who owns what, by when, and
whether it's still open — while explicitly excluding text that merely *looks*
like an action item (quoted emails, code-block examples, cut agenda items,
non-meeting documents).

This is a backend service/library with an API surface; no UI is in scope.

## 2. Background / problem statement

Teams keep meeting notes as Markdown files with no enforced structure.
Action items appear in at least five different surface forms (checkbox
bullets with `-`/`*`/`+`, nested sub-bullets, Markdown tables, inline
`ACTION:` prose, `@mention` style), and the corpus also contains text that
**must not** be extracted as a real action item: forwarded customer quotes,
auditor template examples inside code fences, items cut via HTML comments,
and documents that aren't meeting notes at all. The same task is also often
restated across several weekly meetings with its status changing over time
(open → done), so naive per-file extraction produces duplicate, contradictory
tracking.

Manually triaging this is why the feature is needed.

## 3. Goals

1. Ingest a directory/batch of note files and extract candidate action items.
2. Filter out non-action text with high precision (false positives are worse
   than missed items, since false positives erode trust in the tool).
3. Normalize owner(s) and due date per item, resolving against the meeting's
   attendee list where possible.
4. Recognize when an action item recurs across multiple meetings and track
   it as a single item with a status history, not N duplicates.
5. Expose action items via a queryable API (by owner, status, overdue, note).
6. Never silently lose or misclassify ambiguous input — route it to a review
   queue instead of guessing.
7. Respect confidentiality markers on notes (e.g. "don't share outside this
   group") when exposing data via the API.

## 4. Non-goals (out of scope for v1)

- No UI/dashboard — API/data layer only.
- No ingestion from chat tools (Slack/Teams) — file-based ingestion only.
- No automated notifications/reminders (email, Slack ping) for overdue items
  — the API surfaces them, delivery is a future concern.
- No non-English note support.
- No general-purpose meeting summarization or semantic search over notes
  (separate feature).
- No real-time ingestion (webhook/watch) — batch/on-demand ingestion only
  for v1; may be added later.

## 5. User stories & acceptance criteria

### Epic A — Ingestion

**A1. As the system, I ingest a batch of note files so their content becomes
available for extraction.**

- Given a directory of `.md`/`.txt` files, when ingestion runs, then each
  file is processed independently and a per-file ingestion result (success,
  skipped, error) is returned — one bad file must not abort the batch.
- Given a file with zero bytes, when ingested, then it is recorded with
  `ingestion_status = "empty"`, no action items are extracted, and no error
  is raised to the caller.
- Given a file that is not valid UTF-8 text (e.g. binary/corrupted content),
  when ingested, then it is recorded with `ingestion_status = "unreadable"`
  and excluded from extraction.
- Given a file whose content hash + source path exactly match a
  previously-ingested file, when re-ingested, then it is a no-op (idempotent)
  — it must not create duplicate notes or duplicate action items.
- Given a file with no `# Meeting:` header, no `Date:` line, and no
  `Attendees:` line, when ingested, then it is still accepted as a note with
  `metadata_complete = false`; date falls back to file mtime (flagged as
  `date_source = "file_metadata"`) and owner resolution proceeds without an
  attendee list to validate against.
- Given a file whose body explicitly states it is not meeting notes (e.g.
  "Not a meeting note"), when ingested, then it is flagged
  `likely_non_meeting = true` and routed to the review queue rather than
  auto-extracted.

**A2. As an operator, I want a per-batch ingestion report so I know what
needs attention.**

- Given a completed ingestion run, when I fetch the report, then it lists
  counts per `ingestion_status` and the list of files needing review.

### Epic B — Extraction

**B1. As a user, I want real action items extracted regardless of which
Markdown syntax was used.**

- Given a line matching `- [ ] <text>`, `* [ ] <text>`, `+ [ ] <text>`, or a
  nested/indented version of these, when parsed, then it is extracted as a
  candidate action item.
- Given a line matching `- [x] <text>` (any case), when parsed, then it is
  extracted with `status = "done"`.
- Given a Markdown table with columns recognizable as Owner/Action/Due
  (header names matched case-insensitively, order-independent), when parsed,
  then each data row is extracted as a candidate action item.
- Given a prose line matching an `ACTION:` (or `ACTION -`) prefix pattern,
  when parsed, then it is extracted as a candidate action item.
- Given an `@mention`-style owner (`@anita: audit ...`), when parsed, then
  the mention is extracted as the raw owner token for later resolution.

**B2. As a user, I don't want decoys treated as real action items.**

- Given a checkbox-style line that appears inside a fenced code block
  (```` ``` ````...```` ``` ````), when parsed, then it is excluded from
  extraction entirely (not even routed to review) — it is example/template
  text.
- Given a checkbox-style line inside an HTML comment (`<!-- ... -->`), when
  parsed, then it is excluded from extraction entirely.
- Given a checkbox-style line inside a Markdown blockquote (`> ...`,
  typically a forwarded email/customer quote), when parsed, then it is
  **excluded from the auto-extracted set by default** but retained as a
  `decoy_candidate` with the surrounding context, visible in the review
  queue — never silently discarded, since a real action could theoretically
  be buried in a quote.
- Given note text that explicitly disclaims a nearby item ("not ours", "not
  agreed", "cut from the agenda"), when parsed, then that disclaimer is
  stored alongside the nearest preceding/following checkbox match as
  supporting evidence for the decoy classification.

### Epic C — Owner & due-date normalization

**C1. As a user, I want the owner of an action item resolved to a real
person where possible.**

- Given an owner token that exactly or partially matches exactly one person
  in the note's `Attendees` list (e.g. "Priya N." → "Priya Nair"), when
  resolved, then `owner_resolution = "resolved"` and the canonical person is
  attached.
- Given an owner token that matches **more than one** attendee (e.g. "Priya"
  when both Priya Nair and Priya Shah attended, or a pronoun like "which
  Rahul meant" being ambiguous in the source text), when resolved, then
  `owner_resolution = "ambiguous"`, all candidate people are listed, and the
  item is routed to the review queue — the system must not guess.
- Given an owner expression naming multiple people ("Anita & Rahul to agree
  ...", "Lena (with Priya) to ..."), when resolved, then all named owners are
  attached with roles (`primary`/`secondary` where the text distinguishes
  them, otherwise `co-owner`).
- Given an owner of "Everyone" or no identifiable owner ("TBD to write..."),
  when resolved, then `owner_type = "group"` or `"unassigned"` respectively;
  such items are excluded from per-person views but included in team-wide
  pending lists.

**C2. As a user, I want due dates normalized to a real date where the text
allows it.**

- Given an explicit ISO or unambiguous calendar date ("2026-10-09", "Oct
  3rd", "15 October"), when resolved, then `due_date` is stored as an ISO
  date.
- Given a relative date ("by Friday", "by Wed", "by EOD tomorrow"), when
  resolved, then it is computed relative to the **meeting's date**, not the
  ingestion date, and both the resolved date and the original text are kept.
- Given a fuzzy/non-specific date ("mid-October"), when resolved, then
  `due_date_precision = "approximate"` with a best-effort date plus the
  original text preserved — never silently rounded without flagging.
- Given no due date text at all, when resolved, then `due_date = null`; this
  is valid and must not be treated as an error.

### Epic D — Cross-meeting threading

**D1. As a user, I want the same task tracked as one item across multiple
meetings, not duplicated.**

- Given two action items from different notes with the same resolved
  owner(s) and sufficiently similar normalized task text (e.g. "Priya to
  send revised quote to Acme" appearing open in one week and done the next),
  when a new note is ingested, then the new occurrence is linked to the
  existing thread as a new history entry, the thread's `status` is updated
  to the latest occurrence's status, and no duplicate item is created.
- Given a match confidence below the auto-merge threshold, when detected,
  then the candidate link is placed in the review queue (`possible_duplicate`)
  rather than auto-merged.
- Given an item's history, when queried, then it returns the ordered list of
  `(note_id, meeting_date, status_at_that_time, raw_text)` entries.

### Epic E — Querying

**E1. As a user, I want to list open action items, optionally filtered.**

- Given a request for action items filtered by `owner`, `status`, `note_id`,
  or `overdue=true`, when queried, then only matching, non-decoy, resolved
  items are returned (ambiguous/decoy items are excluded unless
  `include_review_queue=true` is passed).
- Given `overdue=true`, when queried, then items are included only if
  `status != "done"` and `due_date < today` (approximate due dates are
  included using their best-effort date).

**E2. As a reviewer, I want to see and resolve the review queue.**

- Given ambiguous owners, approximate/fuzzy dates flagged for confirmation,
  possible duplicates, and decoy candidates, when I list the review queue,
  then each entry shows the raw text, surrounding context, and the reason it
  needs review.
- Given a reviewer decision (confirm as real / confirm as decoy / pick
  owner / merge into existing thread), when submitted, then the action item
  record is updated accordingly and removed from the queue.

### Epic F — Confidentiality

**F1. As a user, I don't want confidential action items exposed to
unauthorized callers.**

- Given a note whose content indicates restricted sharing (explicit
  statement such as "should not be shared outside this group", or an
  operator-set flag at ingestion time), when such a note is ingested, then
  the note and all action items derived from it inherit
  `confidentiality = "restricted"`.
- Given a query from a caller without elevated access, when restricted items
  would otherwise match, then they are omitted from the response rather than
  erroring (so their existence isn't leaked via error messages).

## 6. Data model

```
Person
  id                 string (uuid)
  canonical_name      string
  aliases[]           string[]        // "Priya N.", "@anita"

Note
  id                  string (uuid)
  source_path         string
  content_hash        string (sha256)
  title               string | null
  meeting_date        date
  date_source         enum("header", "file_metadata")
  attendees[]         string[]        // raw names as listed in the note
  metadata_complete    boolean
  ingestion_status     enum("parsed", "empty", "unreadable", "error")
  likely_non_meeting   boolean
  confidentiality      enum("standard", "restricted")
  ingested_at          datetime

ActionItemThread                       // the de-duplicated, cross-meeting entity
  id                   string (uuid)
  normalized_text      string
  owners[]             { person_id | raw_token, role: enum("primary","co-owner"),
                          owner_type: enum("person","group","unassigned") }
  due_date             date | null
  due_date_precision   enum("exact", "approximate") | null
  due_date_raw_text     string | null
  status               enum("open", "done")
  confidentiality       enum("standard", "restricted")   // inherited, most restrictive wins
  history[]            ActionItemOccurrence[]
  created_at            datetime
  updated_at            datetime

ActionItemOccurrence                    // one mention of the item in one note
  id                   string (uuid)
  thread_id             string (uuid)
  note_id               string (uuid)
  raw_text              string
  surface_form          enum("checkbox", "table_row", "action_prefix", "mention")
  status_at_occurrence  enum("open", "done")
  extraction_confidence  float [0,1]

ReviewQueueEntry
  id                   string (uuid)
  note_id               string (uuid)
  raw_text              string
  surrounding_context    string
  reason                enum("ambiguous_owner", "approximate_date",
                              "possible_duplicate", "decoy_candidate",
                              "likely_non_meeting")
  candidates[]          object[]        // e.g. candidate people, candidate thread ids
  resolved              boolean
  resolution            object | null
```

## 7. API contracts

All endpoints return JSON. Errors use a consistent envelope:
`{ "error": { "code": string, "message": string } }`.

### `POST /notes/ingest`

Ingest one batch of files.

Request:
```json
{ "source_dir": "notes/" }
```
Response `200`:
```json
{
  "batch_id": "b-123",
  "results": [
    { "source_path": "notes/2026-09-01-quote-portal-kickoff.md",
      "note_id": "n-1", "ingestion_status": "parsed" },
    { "source_path": "notes/2026-09-09-notes-final-v2.md",
      "note_id": "n-2", "ingestion_status": "empty" },
    { "source_path": "notes/scratch.md",
      "note_id": null, "ingestion_status": "unreadable" }
  ],
  "counts": { "parsed": 30, "empty": 2, "unreadable": 1, "error": 0 }
}
```

### `GET /notes/{note_id}`
Returns the `Note` record plus its directly-extracted `ActionItemOccurrence[]`.

### `GET /action-items`

Query params: `owner` (person id or name), `status` (`open`|`done`),
`overdue` (bool), `note_id`, `include_review_queue` (bool, default false).

Response `200`:
```json
{
  "items": [
    {
      "thread_id": "t-9",
      "normalized_text": "send revised quote to Acme",
      "owners": [{ "person_id": "p-priya-nair", "role": "primary", "owner_type": "person" }],
      "due_date": "2026-09-05",
      "due_date_precision": "exact",
      "status": "done",
      "history_count": 3
    }
  ]
}
```

### `GET /action-items/{thread_id}`
Returns the full thread including `history[]` with one entry per meeting
occurrence.

### `PATCH /action-items/{thread_id}`
Manual correction (reassign owner, change status, mark as decoy/void).
```json
{ "status": "done" }
```

### `GET /review-queue`
Query params: `reason`, `note_id`.

### `POST /review-queue/{entry_id}/resolve`
```json
{ "resolution": "confirm_owner", "person_id": "p-priya-shah" }
```
or
```json
{ "resolution": "mark_decoy" }
```
or
```json
{ "resolution": "merge_into_thread", "thread_id": "t-9" }
```

### `POST /people/merge`
Merge two person records that turned out to be the same individual (or split
a wrongly-merged alias).
```json
{ "keep": "p-priya-nair", "merge_from": "p-priya-n" }
```

## 8. Edge cases & error handling (summary table)

| Case (source example) | Handling |
|---|---|
| Empty file (`notes-final-v2.md`) | `ingestion_status=empty`, no extraction, batch continues |
| Corrupted/binary content (`scratch.md`) | `ingestion_status=unreadable`, batch continues |
| No header/date/attendees (`untitled.md`) | Accepted, `metadata_complete=false`, date from file mtime |
| Non-meeting doc with a checkbox (`offsite-draft.txt`) | `likely_non_meeting=true`, routed to review queue, not auto-extracted |
| Checkbox inside fenced code block (auditor template) | Excluded entirely, never surfaced |
| Checkbox inside HTML comment (cut agenda item) | Excluded entirely, never surfaced |
| Checkbox inside blockquote (forwarded customer email) | Excluded from auto-extraction, kept as `decoy_candidate` in review queue |
| `[x]` checked items | Extracted with `status=done` |
| Mixed bullet markers `-`/`*`/`+`, nested bullets | All normalized to the same extraction path |
| Table-based action items | Dedicated table parser, header-name matched |
| `ACTION:` prose line | Dedicated prefix parser |
| `@mention` owner | Raw token captured, resolved like any owner |
| Owner ambiguous across attendees (two Priyas, "which Rahul") | `owner_resolution=ambiguous`, routed to review queue, never guessed |
| Joint ownership (`Anita & Rahul`, `Lena (with Priya)`) | Multiple owners stored with role |
| Group/unassigned owner (`Everyone`, `TBD`) | `owner_type=group`/`unassigned`, excluded from per-person views |
| Relative due date (`by Friday`) | Resolved relative to meeting date, original text preserved |
| Fuzzy due date (`mid-October`) | `due_date_precision=approximate`, original text preserved |
| No due date | `due_date=null`, valid, not an error |
| Same task recurring across weekly notes | Threaded into one `ActionItemThread`, status follows latest occurrence |
| Low-confidence thread match | Routed to review as `possible_duplicate`, not auto-merged |
| Duplicate ingestion (zip re-containing same files) | Idempotent via content hash + source path, no duplicate records |
| Confidential note (pen-test findings) | `confidentiality=restricted` inherited by its action items, filtered out of unauthorized queries silently (no existence leak) |
| Partial batch failure | Per-file result reporting; one bad file never fails the whole batch |

## 9. Open questions

1. What's the authoritative list of people/aliases — seeded manually, or
   inferred purely from `Attendees:` lines across all notes?
2. Auto-merge confidence threshold for thread de-duplication (Epic D) —
   needs a concrete value chosen during implementation and tuned against a
   labeled sample of this note corpus.
3. Who has "elevated access" for restricted/confidential items (Epic F) —
   role-based? Per-note allowlist from attendees?
4. Should `likely_non_meeting` files be excluded from ingestion entirely, or
   always ingested-but-flagged as currently specified?

---
*This spec intentionally leaves the review-queue resolution UI and the
confidence-scoring model's internals unspecified — those are implementation
details to settle in design, not product behavior requiring sign-off here.*
