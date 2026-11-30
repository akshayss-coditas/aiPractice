from __future__ import annotations

import re

from src.models import ActionItemCandidate, OwnerRef, OwnerResolution, OwnerRole, OwnerType

_GROUP_WORDS = {"everyone", "team", "all"}
_UNASSIGNED_WORDS = {"tbd", "unassigned"}

_MENTION_RE = re.compile(r"^@(?P<name>[A-Za-z][\w.]*)\s*:\s*(?P<rest>.+)$")
_OWNER_TO_RE = re.compile(r"^(?P<owner>.+?)\s+to\s+(?P<rest>.+)$")
_WITH_RE = re.compile(r"^(?P<primary>.+?)\s*\(\s*with\s+(?P<secondary>.+?)\s*\)\s*$", re.IGNORECASE)
_AMP_SPLIT_RE = re.compile(r"\s*(?:&|\band\b)\s*", re.IGNORECASE)


def parse_owner_expression(raw_text: str) -> tuple[str | None, str]:
    """Split "<owner expr> to <action>" or "@mention: <action>" into (owner_expr, rest).
    Returns (None, raw_text) when no owner expression can be identified.
    """
    mention_match = _MENTION_RE.match(raw_text)
    if mention_match:
        return mention_match.group("name"), mention_match.group("rest")

    owner_match = _OWNER_TO_RE.match(raw_text)
    if owner_match:
        return owner_match.group("owner").strip(), owner_match.group("rest")

    return None, raw_text


def split_owner_names(owner_expr: str) -> list[tuple[str, OwnerRole]]:
    """Split an owner expression into (raw_name, role) pairs."""
    with_match = _WITH_RE.match(owner_expr)
    if with_match:
        return [
            (with_match.group("primary").strip(), OwnerRole.PRIMARY),
            (with_match.group("secondary").strip(), OwnerRole.CO_OWNER),
        ]

    parts = _AMP_SPLIT_RE.split(owner_expr)
    if len(parts) > 1:
        return [(part.strip(), OwnerRole.CO_OWNER) for part in parts if part.strip()]

    return [(owner_expr.strip(), OwnerRole.PRIMARY)]


def _tokenize_name(name: str) -> list[str]:
    cleaned = re.sub(r"[.,]", "", name).strip().lower()
    return [w for w in cleaned.split() if w]


def match_attendees(name_token: str, attendees: list[str]) -> list[str]:
    """Return the list of attendee full names matching `name_token`."""
    token_words = _tokenize_name(name_token)
    if not token_words:
        return []

    matches = []
    for attendee in attendees:
        attendee_words = _tokenize_name(attendee)
        if not attendee_words or token_words[0] != attendee_words[0]:
            continue
        if len(token_words) == 1:
            matches.append(attendee)
            continue
        # second token treated as a last-name / last-initial hint, e.g. "Priya N." -> "Priya Nair"
        if len(attendee_words) > 1 and attendee_words[1].startswith(token_words[1]):
            matches.append(attendee)
    return matches


def _resolve_single_owner(raw_name: str, role: OwnerRole, attendees: list[str]) -> OwnerRef:
    normalized = raw_name.strip().lower()

    if normalized in _GROUP_WORDS:
        return OwnerRef(role=role, owner_type=OwnerType.GROUP, raw_token=raw_name)
    if normalized in _UNASSIGNED_WORDS or not normalized:
        return OwnerRef(role=role, owner_type=OwnerType.UNASSIGNED, raw_token=raw_name)

    matches = match_attendees(raw_name, attendees)
    if len(matches) == 1:
        return OwnerRef(role=role, owner_type=OwnerType.PERSON, raw_token=raw_name, person_id=matches[0])
    if len(matches) > 1:
        return OwnerRef(role=role, owner_type=OwnerType.PERSON, raw_token=raw_name, candidates=matches)
    # No attendee match at all (or no attendee list): still a person reference, just unresolved.
    return OwnerRef(role=role, owner_type=OwnerType.PERSON, raw_token=raw_name)


def resolve_owners_for_candidate(candidate: ActionItemCandidate, attendees: list[str]) -> list[OwnerRef]:
    if candidate.owner_tokens:
        return [_resolve_single_owner(token, OwnerRole.PRIMARY, attendees) for token in candidate.owner_tokens]

    owner_expr, _rest = parse_owner_expression(candidate.raw_text)
    if owner_expr is None:
        return [OwnerRef(role=OwnerRole.PRIMARY, owner_type=OwnerType.UNASSIGNED, raw_token="")]

    return [_resolve_single_owner(name, role, attendees) for name, role in split_owner_names(owner_expr)]


def overall_owner_resolution(owners: list[OwnerRef]) -> OwnerResolution:
    if any(o.owner_type == OwnerType.PERSON and o.candidates for o in owners):
        return OwnerResolution.AMBIGUOUS
    if any(o.owner_type == OwnerType.PERSON and o.person_id is None and not o.candidates for o in owners):
        return OwnerResolution.UNRESOLVED
    return OwnerResolution.RESOLVED
