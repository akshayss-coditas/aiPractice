from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date as Date
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


class IngestionStatus(str, Enum):
    PARSED = "parsed"
    EMPTY = "empty"
    UNREADABLE = "unreadable"
    ERROR = "error"


class DateSource(str, Enum):
    HEADER = "header"
    FILE_METADATA = "file_metadata"


class Confidentiality(str, Enum):
    STANDARD = "standard"
    RESTRICTED = "restricted"


class LineContext(str, Enum):
    PLAIN = "plain"
    CODE_FENCE = "code_fence"
    COMMENT = "comment"
    BLOCKQUOTE = "blockquote"


class ItemStatus(str, Enum):
    OPEN = "open"
    DONE = "done"


class SurfaceForm(str, Enum):
    CHECKBOX = "checkbox"
    TABLE_ROW = "table_row"
    ACTION_PREFIX = "action_prefix"


class OwnerResolution(str, Enum):
    RESOLVED = "resolved"
    AMBIGUOUS = "ambiguous"
    UNRESOLVED = "unresolved"


class OwnerType(str, Enum):
    PERSON = "person"
    GROUP = "group"
    UNASSIGNED = "unassigned"


class OwnerRole(str, Enum):
    PRIMARY = "primary"
    CO_OWNER = "co_owner"


class DueDatePrecision(str, Enum):
    EXACT = "exact"
    APPROXIMATE = "approximate"


class ReviewReason(str, Enum):
    AMBIGUOUS_OWNER = "ambiguous_owner"
    APPROXIMATE_DATE = "approximate_date"
    POSSIBLE_DUPLICATE = "possible_duplicate"
    DECOY_CANDIDATE = "decoy_candidate"
    LIKELY_NON_MEETING = "likely_non_meeting"


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


@dataclass
class Note:
    id: str
    source_path: str
    content_hash: str
    raw_content: str
    title: Optional[str]
    meeting_date: Optional[Date]
    date_source: Optional[DateSource]
    attendees: list[str]
    metadata_complete: bool
    ingestion_status: IngestionStatus
    likely_non_meeting: bool = False
    confidentiality: Confidentiality = Confidentiality.STANDARD
    ingested_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class OwnerRef:
    role: OwnerRole
    owner_type: OwnerType
    raw_token: str
    person_id: Optional[str] = None
    candidates: list[str] = field(default_factory=list)


@dataclass
class ActionItemCandidate:
    raw_text: str
    surface_form: SurfaceForm
    status: ItemStatus
    note_id: str
    line_no: int
    owner_tokens: list[str] = field(default_factory=list)
    due_text: Optional[str] = None


@dataclass
class DecoyCandidate:
    raw_text: str
    note_id: str
    line_no: int
    context: LineContext
    reason_detail: str


@dataclass
class Person:
    id: str
    canonical_name: str
    aliases: list[str] = field(default_factory=list)


@dataclass
class ActionItemOccurrence:
    id: str
    thread_id: str
    note_id: str
    raw_text: str
    surface_form: SurfaceForm
    status_at_occurrence: ItemStatus
    meeting_date: Optional[Date]
    extraction_confidence: float = 1.0


@dataclass
class ActionItemThread:
    id: str
    normalized_text: str
    owners: list[OwnerRef]
    due_date: Optional[Date]
    due_date_precision: Optional[DueDatePrecision]
    due_date_raw_text: Optional[str]
    status: ItemStatus
    confidentiality: Confidentiality
    owner_resolution: OwnerResolution
    history: list[ActionItemOccurrence] = field(default_factory=list)


@dataclass
class ReviewQueueEntry:
    id: str
    note_id: str
    raw_text: str
    surrounding_context: str
    reason: ReviewReason
    candidates: list[dict] = field(default_factory=list)
    resolved: bool = False
    resolution: Optional[dict] = None
    thread_id: Optional[str] = None
