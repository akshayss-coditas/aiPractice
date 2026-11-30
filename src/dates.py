from __future__ import annotations

import re
from datetime import date as Date
from datetime import timedelta
from typing import Optional

from src.models import DueDatePrecision

_MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
_MONTH_PATTERN = "|".join(sorted(_MONTHS.keys(), key=len, reverse=True))

_WEEKDAYS = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thurs": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}
_WEEKDAY_PATTERN = "|".join(sorted(_WEEKDAYS.keys(), key=len, reverse=True))

_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_MONTH_DAY_RE = re.compile(
    rf"\b(?P<month>{_MONTH_PATTERN})\.?\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\b", re.IGNORECASE
)
_DAY_MONTH_RE = re.compile(
    rf"\b(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<month>{_MONTH_PATTERN})\.?\b", re.IGNORECASE
)
_MID_MONTH_RE = re.compile(rf"\bmid[- ](?P<month>{_MONTH_PATTERN})\b", re.IGNORECASE)
_TOMORROW_RE = re.compile(r"\b(?:eod\s+)?tomorrow\b", re.IGNORECASE)
_WEEKDAY_RE = re.compile(rf"\bby\s+(?P<weekday>{_WEEKDAY_PATTERN})\b", re.IGNORECASE)


def _next_weekday(from_date: Date, target_weekday: int) -> Date:
    delta = (target_weekday - from_date.weekday()) % 7
    if delta == 0:
        delta = 7
    return from_date + timedelta(days=delta)


class NormalizedDueDate:
    def __init__(self, due_date: Optional[Date], precision: Optional[DueDatePrecision], raw_text: Optional[str]):
        self.due_date = due_date
        self.precision = precision
        self.raw_text = raw_text


def normalize_due_date(text: str, meeting_date: Date) -> NormalizedDueDate:
    iso_match = _ISO_RE.search(text)
    if iso_match:
        year, month, day = (int(g) for g in iso_match.groups())
        return NormalizedDueDate(Date(year, month, day), DueDatePrecision.EXACT, iso_match.group(0))

    month_day_match = _MONTH_DAY_RE.search(text)
    if month_day_match:
        month = _MONTHS[month_day_match.group("month").lower()]
        day = int(month_day_match.group("day"))
        return NormalizedDueDate(
            Date(meeting_date.year, month, day), DueDatePrecision.EXACT, month_day_match.group(0)
        )

    day_month_match = _DAY_MONTH_RE.search(text)
    if day_month_match:
        month = _MONTHS[day_month_match.group("month").lower()]
        day = int(day_month_match.group("day"))
        return NormalizedDueDate(
            Date(meeting_date.year, month, day), DueDatePrecision.EXACT, day_month_match.group(0)
        )

    mid_month_match = _MID_MONTH_RE.search(text)
    if mid_month_match:
        month = _MONTHS[mid_month_match.group("month").lower()]
        return NormalizedDueDate(
            Date(meeting_date.year, month, 15), DueDatePrecision.APPROXIMATE, mid_month_match.group(0)
        )

    tomorrow_match = _TOMORROW_RE.search(text)
    if tomorrow_match:
        return NormalizedDueDate(
            meeting_date + timedelta(days=1), DueDatePrecision.EXACT, tomorrow_match.group(0)
        )

    weekday_match = _WEEKDAY_RE.search(text)
    if weekday_match:
        target = _WEEKDAYS[weekday_match.group("weekday").lower()]
        return NormalizedDueDate(
            _next_weekday(meeting_date, target), DueDatePrecision.EXACT, weekday_match.group(0)
        )

    return NormalizedDueDate(None, None, None)
