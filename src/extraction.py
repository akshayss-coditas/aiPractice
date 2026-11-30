from __future__ import annotations

import re

from src.line_context import classify_lines
from src.models import (
    ActionItemCandidate,
    DecoyCandidate,
    ItemStatus,
    LineContext,
    Note,
    SurfaceForm,
)

_CHECKBOX_RE = re.compile(r"^\s*[-*+]\s+\[([ xX])\]\s*(.+?)\s*$")
_ACTION_PREFIX_RE = re.compile(r"^\s*ACTION\s*[:\-]\s*(.+?)\s*$", re.IGNORECASE)
_TABLE_ROW_RE = re.compile(r"^\s*\|(.+)\|\s*$")
_TABLE_SEPARATOR_RE = re.compile(r"^\s*\|?[\s:\-|]+\|[\s:\-|]*\|?\s*$")
_BLOCKQUOTE_STRIP_RE = re.compile(r"^(\s*>)+\s*")


def _split_row(line: str) -> list[str]:
    inner = line.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|"):
        inner = inner[:-1]
    return [cell.strip() for cell in inner.split("|")]


def _find_table_blocks(lines: list[str]) -> list[tuple[int, int, dict[str, int]]]:
    """Return (header_line_idx, data_start_idx, column_index_by_name) for each table found."""
    blocks: list[tuple[int, int, dict[str, int]]] = []
    i = 0
    while i < len(lines) - 1:
        header_match = _TABLE_ROW_RE.match(lines[i])
        sep_match = _TABLE_SEPARATOR_RE.match(lines[i + 1]) if header_match else None
        if header_match and sep_match and "-" in lines[i + 1]:
            headers = [h.lower() for h in _split_row(lines[i])]
            col_index = {name: idx for idx, name in enumerate(headers)}
            if "action" in col_index or ("owner" in col_index and "due" in col_index):
                blocks.append((i, i + 2, col_index))
        i += 1
    return blocks


def extract_candidates(note: Note) -> tuple[list[ActionItemCandidate], list[DecoyCandidate]]:
    lines = note.raw_content.splitlines()
    contexts = classify_lines(note.raw_content)

    candidates: list[ActionItemCandidate] = []
    decoys: list[DecoyCandidate] = []

    table_blocks = _find_table_blocks(lines)
    table_lines_consumed: set[int] = set()
    for header_idx, data_start, col_index in table_blocks:
        row_idx = data_start
        while row_idx < len(lines) and _TABLE_ROW_RE.match(lines[row_idx]):
            table_lines_consumed.add(row_idx)
            if contexts[row_idx] == LineContext.PLAIN:
                cells = _split_row(lines[row_idx])
                action_text = cells[col_index["action"]] if "action" in col_index else None
                owner_text = cells[col_index["owner"]] if "owner" in col_index else None
                due_text = cells[col_index["due"]] if "due" in col_index else None
                raw_text = action_text if action_text else " | ".join(cells)
                candidates.append(
                    ActionItemCandidate(
                        raw_text=raw_text,
                        surface_form=SurfaceForm.TABLE_ROW,
                        status=ItemStatus.OPEN,
                        note_id=note.id,
                        line_no=row_idx + 1,
                        owner_tokens=[owner_text] if owner_text else [],
                        due_text=due_text or None,
                    )
                )
            row_idx += 1

    for idx, line in enumerate(lines):
        if idx in table_lines_consumed:
            continue

        context = contexts[idx]
        match_target = _BLOCKQUOTE_STRIP_RE.sub("", line) if context == LineContext.BLOCKQUOTE else line

        checkbox_match = _CHECKBOX_RE.match(match_target)
        action_match = _ACTION_PREFIX_RE.match(match_target) if not checkbox_match else None

        if not checkbox_match and not action_match:
            continue

        if context in (LineContext.CODE_FENCE, LineContext.COMMENT):
            continue

        if context == LineContext.BLOCKQUOTE:
            decoys.append(
                DecoyCandidate(
                    raw_text=line.strip(),
                    note_id=note.id,
                    line_no=idx + 1,
                    context=context,
                    reason_detail="Line appears inside a blockquote (likely a forwarded/quoted message).",
                )
            )
            continue

        if checkbox_match:
            checked, text = checkbox_match.groups()
            candidates.append(
                ActionItemCandidate(
                    raw_text=text,
                    surface_form=SurfaceForm.CHECKBOX,
                    status=ItemStatus.DONE if checked.lower() == "x" else ItemStatus.OPEN,
                    note_id=note.id,
                    line_no=idx + 1,
                )
            )
        elif action_match:
            candidates.append(
                ActionItemCandidate(
                    raw_text=action_match.group(1),
                    surface_form=SurfaceForm.ACTION_PREFIX,
                    status=ItemStatus.OPEN,
                    note_id=note.id,
                    line_no=idx + 1,
                )
            )

    return candidates, decoys
