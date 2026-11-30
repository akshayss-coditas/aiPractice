from datetime import date

from src.dates import normalize_due_date
from src.models import DueDatePrecision


def test_explicit_iso_date_is_exact():
    result = normalize_due_date("Anita to own the task, due 2026-10-09", date(2026, 9, 1))

    assert result.due_date == date(2026, 10, 9)
    assert result.precision == DueDatePrecision.EXACT


def test_relative_by_friday_resolves_against_meeting_date_not_today():
    meeting_date = date(2026, 9, 1)  # Tuesday

    result = normalize_due_date("Priya to send the revised quote to Acme by Friday", meeting_date)

    assert result.due_date == date(2026, 9, 4)
    assert result.precision == DueDatePrecision.EXACT
    assert result.raw_text.lower() == "by friday"


def test_eod_tomorrow_resolves_relative_to_meeting_date():
    meeting_date = date(2026, 9, 21)

    result = normalize_due_date("Sam to write the postmortem by EOD tomorrow", meeting_date)

    assert result.due_date == date(2026, 9, 22)
    assert result.precision == DueDatePrecision.EXACT


def test_fuzzy_mid_month_is_approximate_and_preserves_raw_text():
    meeting_date = date(2026, 9, 30)

    result = normalize_due_date("Sam to propose the on-call rotation by mid-October", meeting_date)

    assert result.due_date == date(2026, 10, 15)
    assert result.precision == DueDatePrecision.APPROXIMATE
    assert "mid-october" in result.raw_text.lower()


def test_day_month_and_month_day_orderings_both_parse():
    meeting_date = date(2026, 9, 30)

    assert normalize_due_date("results due 15 October", meeting_date).due_date == date(2026, 10, 15)
    assert normalize_due_date("Meera to finalise the Q4 sales targets by Oct 3rd", meeting_date).due_date == date(
        2026, 10, 3
    )


def test_no_due_date_text_returns_none_without_error():
    result = normalize_due_date("Rahul to fix the pagination bug", date(2026, 9, 15))

    assert result.due_date is None
    assert result.precision is None
    assert result.raw_text is None
