"""
Layer 1 — the rules over the columns: SLA class, handling outcome, rejection reason and
duplicate indicator (BO v1.1 §4–§5).

Each is deterministic, recomputed on every run, never frozen and never a model's:

* **SLA class** — the severity looked up in the tenant's SLA registry.
  A severity no class lists is «unspecified», reported, never dropped (§5 rule 1).
* **Deadline, on time, overdue** — the class target counted in the class's unit:
  calendar hours, working hours or working days on the tenant's working calendar (with
  its public holidays). On time is always computed from the timestamps (closed − opened
  ≤ target); the CRM's own flag is a separate figure (the BO's CRM-flag ruling,
  re-ruled 2026-11-11).
  A case with no closure date is open: never on time, and *overdue* when its deadline
  had passed by the period end — measured at the period end so a re-run reproduces it.
* **Handling outcome** — approved · rejected · completed · open, exclusive and
  summing to the total: an open case counts only as open until it closes (the BO's
  outcomes ruling). A closed case whose status the status vocabulary does not name is «unspecified».
* **Rejection reason** — for a formally rejected complaint: the category's reason
  first (a duplicate or out-of-jurisdiction category), then the resolution keywords,
  else «other» (the BO's rejection-reason ruling). Rule only.
* **Duplicate indicator** — a duplicate keyword in the resolution: a data-quality
  signal beside the formal duplicate category, never used to reclassify.

The formal rejection rate reads the *status* (the BO's rejection-rate ruling): a
rejected-status case still open counts as rejected there, and as open in the handling
outcome — the handling subsection says why the two differ.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from ..models.enums import PeriodGranularity
from ..models.period import Period
from ..models.reference import ReferenceLists
from ..models.settings import SlaClass, SlaUnit, TenantSettings, WorkingCalendar
from .parse import Case
from .taxonomy import CategoryIndex
from .text import fold_text

__all__ = ["Calendar", "apply_handling", "deadline_for", "period_close", "sla_class_of"]

UNSPECIFIED = "unspecified"


class Calendar:
    """The tenant's working calendar: working weekdays, hours and holidays."""

    def __init__(self, calendar: WorkingCalendar, holidays: list[date]) -> None:
        self.weekdays = set(calendar.weekdays)
        self.start = calendar.start
        self.end = calendar.end
        self.holidays = set(holidays)

    @classmethod
    def of(cls, settings: TenantSettings) -> "Calendar":
        return cls(settings.calendar(), settings.working_calendar.holiday_dates())

    def working(self, day: date) -> bool:
        return day.weekday() in self.weekdays and day not in self.holidays

    def add_working_days(self, opened: datetime, days: float) -> datetime:
        """The end of the n-th working day after the opening day (the first working
        day after it is day 1). A fraction rounds up to a whole day."""
        whole = int(days) if float(days).is_integer() else int(days) + 1
        day = opened.date()
        counted = 0
        while counted < whole:
            day += timedelta(days=1)
            if self.working(day):
                counted += 1
        return datetime.combine(day, time(23, 59, 59))

    def add_working_hours(self, opened: datetime, hours: float) -> datetime:
        """Walk the working windows forward from the opening until ``hours`` are spent."""
        remaining = timedelta(hours=hours)
        cursor = opened
        for _ in range(3660):  # ten years of days: a bound, never reached
            day = cursor.date()
            if self.working(day):
                window_start = datetime.combine(day, self.start)
                window_end = datetime.combine(day, self.end)
                begin = max(cursor, window_start)
                if begin < window_end:
                    available = window_end - begin
                    if remaining <= available:
                        return begin + remaining
                    remaining -= available
            cursor = datetime.combine(day + timedelta(days=1), time(0, 0))
        return cursor


def period_close(period: Period) -> datetime:
    """The end of the labelled period — the last moment of its month, quarter, half or
    year — or the last opening date when the data runs past it. Overdue is measured
    here, so a re-run counts the same cases (§5 rule 3)."""
    months = {PeriodGranularity.MONTHLY: 1, PeriodGranularity.QUARTERLY: 3,
              PeriodGranularity.SEMI_ANNUAL: 6, PeriodGranularity.ANNUAL: 12}[period.granularity]
    last_month = period.index * months if period.granularity is not PeriodGranularity.ANNUAL else 12
    if last_month == 12:
        close = date(period.year, 12, 31)
    else:
        close = date(period.year, last_month + 1, 1) - timedelta(days=1)
    return datetime.combine(max(close, period.end), time(23, 59, 59))


def sla_class_of(severity: str, registry: list[SlaClass]) -> str:
    """The SLA class — the registry class a recorded severity belongs to, or «unspecified»."""
    folded = fold_text(severity)
    if not folded:
        return UNSPECIFIED
    for cls in registry:
        if any(fold_text(v) == folded for v in cls.severity_values):
            return cls.key
    return UNSPECIFIED


def deadline_for(opened: datetime | None, cls: SlaClass | None, calendar: Calendar) -> datetime | None:
    if opened is None or cls is None:
        return None
    if cls.unit is SlaUnit.CALENDAR_HOURS:
        return opened + timedelta(hours=cls.target)
    if cls.unit is SlaUnit.WORKING_HOURS:
        return calendar.add_working_hours(opened, cls.target)
    return calendar.add_working_days(opened, cls.target)


def _matches(value: str, words: list[str]) -> bool:
    folded = fold_text(value)
    return bool(folded) and any(fold_text(w) == folded for w in words if w)


def _contains(text: str, words: list[str]) -> bool:
    folded = fold_text(text)
    return bool(folded) and any(fold_text(w) and fold_text(w) in folded for w in words)


def apply_handling(cases: list[Case], settings: TenantSettings, categories: CategoryIndex,
                   period_end: date | datetime, refs: ReferenceLists) -> None:
    """Set the SLA class, outcome, rejection reason and duplicate flag, the deadline, on time and overdue on every case, in place."""
    sla_classes = refs.sla_classes()
    registry = {c.key: c for c in sla_classes}
    calendar = Calendar.of(settings)
    end = period_end if isinstance(period_end, datetime) else datetime.combine(period_end, time(23, 59, 59))
    vocab = refs.status_vocabulary()
    for case in cases:
        # The SLA class and the timeliness the class implies.
        case.sla_class = sla_class_of(case.severity, sla_classes)
        cls = registry.get(case.sla_class)
        case.deadline = deadline_for(case.opened, cls, calendar)
        if case.closed is not None and case.deadline is not None:
            case.on_time = case.closed <= case.deadline
        else:
            case.on_time = None
        case.overdue = case.closed is None and case.deadline is not None and case.deadline < end

        # The handling outcome — exclusive: open first, then the status.
        case.status_rejected = _matches(case.status, vocab.rejected)
        if case.closed is None:
            case.outcome = "open"
        elif _matches(case.status, vocab.approved):
            case.outcome = "approved"
        elif case.status_rejected:
            case.outcome = "rejected"
        elif _matches(case.status, vocab.completed):
            case.outcome = "completed"
        else:
            case.outcome = UNSPECIFIED

        # The rejection reason — the category first, then the resolution keywords, else other.
        case.rejection_reason = None
        if case.status_rejected:
            reason = categories.rejection_reason(case.category)
            if not reason:
                for key, words in vocab.rejection_keywords.items():
                    if _contains(case.resolution_text, words):
                        reason = key
                        break
            case.rejection_reason = reason or "other"

        # The duplicate marker in the resolution.
        case.duplicate_flag = _contains(case.resolution_text, settings.duplicate_keywords)
