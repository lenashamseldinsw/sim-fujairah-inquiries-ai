"""
What the data could not show: the tables an absent column leaves empty.

Every column but the four that classification cannot run without (case id,
description, resolution, opening date) is optional, and the column is the key, not the
value:

  * *not supplied* — no record carries the key; the export does not have the column;
  * *empty* — the key is sent, blank on every record.

A table can stand on its columns two ways. Most draw on any one of them
(``TABLE_DEPENDENCIES``): the table has a gap when every one is missing. Timeliness needs
all of them — the severity picks the deadline, the closure date measures it
(``TABLE_REQUIRES``): the table has a gap when any one is missing, and the gap names
the missing ones. Either way the gap is *not supplied* when all of its columns are
absent, *empty* otherwise. When every table of a section has a gap of the same kind,
the section is reported once instead of table by table; a section holding a table that
stands on no optional column (the monthly distribution, the categories) never is.

Detection is the engine's; nothing here writes prose. A gap carries a code, its scope
(a table id or a section key) and the columns involved; the report prints a fixed note
in place of the table and its paragraph, the narrative field that describes it is not
written, and the output that stands on it is absent with the reason (the CDA domain's
method — its ``engine/gaps.py``).

Inputs that are not columns — the deadline registry, the status values, a setting —
leave a subsection unavailable for a different reason, explained by its own note; an
indicator the export lacks is also a recommendation in ``METRIC_GAPS``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Iterable

__all__ = [
    "GapCode", "DataGap", "TABLE_DEPENDENCIES", "TABLE_REQUIRES", "SECTION_TABLES", "NOT_SUPPLIED_CODES",
    "structural_gaps", "structural_gap_for", "section_gap", "missing_columns",
]


class GapCode(StrEnum):
    TABLE_NOT_SUPPLIED = "table_not_supplied"
    TABLE_EMPTY = "table_empty"
    SECTION_NOT_SUPPLIED = "section_not_supplied"
    SECTION_EMPTY = "section_empty"


NOT_SUPPLIED_CODES = frozenset({GapCode.TABLE_NOT_SUPPLIED, GapCode.SECTION_NOT_SUPPLIED})


@dataclass(frozen=True)
class DataGap:
    code: GapCode
    scope: str
    columns: tuple[str, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code.value, "scope": self.scope, "columns": list(self.columns)}


# Tables that draw on any one of these optional columns, by the table's stable id (the
# bundle's ``sections[...].tables``). The owners table counts only with agent-level
# reporting on: off, it is a setting, not a gap.
TABLE_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "channels": ("channel",),
    "outcomes": ("status",),
    "departments": ("department",),
    "owners": ("owner",),
}

# Tables that need every one of these: the deadline is the severity's class, measured to
# the closure date.
TABLE_REQUIRES: dict[str, tuple[str, ...]] = {
    "sla_by_class": ("severity", "closed_datetime"),
    "late_by_bundle": ("severity", "closed_datetime"),
}

# Every table of each section that can hold a gap, core ones included: a section is
# reported empty only when all of its tables are.
SECTION_TABLES: dict[str, tuple[str, ...]] = {
    "statistics": ("monthly", "categories", "channels", "outcomes", "sla_by_class", "departments", "contact_types",
                   "owners"),
    "root_causes": ("bundles", "bundle_by_category", "top_root_causes", "late_by_bundle"),
}


def missing_columns(supplied: Iterable[str], empty: Iterable[str], optional: Iterable[str]) -> tuple[set[str], set[str]]:
    """The optional columns with nothing to show: (not supplied, supplied but empty)."""
    supplied, empty = set(supplied), set(empty)
    return {c for c in optional if c not in supplied}, {c for c in optional if c in supplied and c in empty}


def structural_gaps(absent: set[str], empty: set[str], *, owners: bool = False) -> list[DataGap]:
    """A gap for every table with nothing to show, a section's collapsed into one.
    ``owners``: agent-level reporting is on, so the owners table is expected."""
    missing = absent | empty
    table_gaps: dict[str, tuple[GapCode, tuple[str, ...]]] = {}

    def raise_gap(table: str, columns: tuple[str, ...]) -> None:
        code = GapCode.TABLE_NOT_SUPPLIED if all(c in absent for c in columns) else GapCode.TABLE_EMPTY
        table_gaps[table] = (code, columns)

    for table, columns in TABLE_DEPENDENCIES.items():
        if table == "owners" and not owners:
            continue
        if columns and all(c in missing for c in columns):
            raise_gap(table, columns)
    for table, columns in TABLE_REQUIRES.items():
        gone = tuple(c for c in columns if c in missing)
        if gone:
            raise_gap(table, gone)

    gaps: list[DataGap] = []
    covered: set[str] = set()
    for section, tables in SECTION_TABLES.items():
        expected = tuple(t for t in tables if t != "owners" or owners)
        codes = {table_gaps[t][0] if t in table_gaps else None for t in expected}
        if not expected or None in codes or len(codes) != 1:
            continue
        code = GapCode.SECTION_NOT_SUPPLIED if codes == {GapCode.TABLE_NOT_SUPPLIED} else GapCode.SECTION_EMPTY
        columns = tuple(sorted({c for t in expected for c in table_gaps[t][1]}))
        gaps.append(DataGap(code, section, columns))
        covered.update(expected)
    gaps += [DataGap(code, table, columns) for table, (code, columns) in table_gaps.items() if table not in covered]
    return gaps


def structural_gap_for(data_gaps: list[dict[str, Any]], table: str) -> dict[str, Any] | None:
    """The gap that empties ``table`` — raised for the table itself or for its section."""
    section = next((s for s, tables in SECTION_TABLES.items() if table in tables), None)
    return next((g for g in data_gaps or [] if g.get("scope") in (table, section)), None)


def section_gap(data_gaps: list[dict[str, Any]], section: str) -> dict[str, Any] | None:
    """The gap that empties a whole section, or None."""
    return next((g for g in data_gaps or [] if g.get("scope") == section), None)
