"""
What the data could not show: the tables an absent column leaves empty.

Every column but the four that classification cannot run without (case id,
description, resolution, opening date) is optional, and the column is the key, not the
value:

  * *not supplied* — no record carries the key; the export does not have the column;
  * *empty* — the key is sent, blank on every record.

A table has a gap when every column it can draw on is one or the other: *not supplied*
when all of them are absent, *empty* otherwise. When every table of a section has a gap
of the same kind, the section is reported once instead of table by table; a section
whose tables are missing for different reasons keeps one gap per table. A table that
stands on no optional column (the monthly distribution, the main services) never has
one, so a section holding such a table is never reported empty.

Detection is the engine's; nothing here writes prose. A gap carries a code, its scope
(a table id or a section key) and the columns involved; the report prints a fixed note
in place of the table and its paragraph, the narrative field that describes it is not
written, and the output that stands on it is absent with the reason (the CDA domain's
method — its ``engine/gaps.py``).

An indicator the tenant does not record yet, or a reference list not sent, is a
different kind of gap — a recommendation in ``METRIC_GAPS``, not a note.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Iterable

__all__ = [
    "GapCode", "DataGap", "TABLE_DEPENDENCIES", "SECTION_TABLES", "NOT_SUPPLIED_CODES",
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


# The optional columns each table can draw on, by the table's stable id (the bundle's
# ``sections[...].tables``). A table has a gap only when every one of them is missing:
# timeliness reads the SLA status and, when that is blank, the status text.
TABLE_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "channels": ("channel",),
    "recorded_vs_true": ("crm_service",),
    "timeliness": ("sla_status", "status"),
    "near_over_by_service": ("sla_status", "status"),
    "near_over_by_bundle": ("sla_status", "status"),
}

# Every table of each shown section, core ones included: a section is reported empty only
# when all of its tables are. The retired sections' tables come back with them.
SECTION_TABLES: dict[str, tuple[str, ...]] = {
    "statistics": ("monthly", "main_services", "sub_classifications", "channels", "recorded_vs_true",
                   "timeliness", "near_over_by_service"),
    "root_causes": ("bundles", "bundle_by_service", "top_root_causes", "near_over_by_bundle"),
}


def missing_columns(supplied: Iterable[str], empty: Iterable[str], optional: Iterable[str]) -> tuple[set[str], set[str]]:
    """The optional columns with nothing to show: (not supplied, supplied but empty)."""
    supplied, empty = set(supplied), set(empty)
    return {c for c in optional if c not in supplied}, {c for c in optional if c in supplied and c in empty}


def structural_gaps(absent: set[str], empty: set[str]) -> list[DataGap]:
    """A gap for every table with nothing to show, a section's collapsed into one."""
    missing = absent | empty
    table_gaps: dict[str, GapCode] = {}
    for table, columns in TABLE_DEPENDENCIES.items():
        if columns and all(c in missing for c in columns):
            table_gaps[table] = (GapCode.TABLE_NOT_SUPPLIED if all(c in absent for c in columns)
                                 else GapCode.TABLE_EMPTY)
    gaps: list[DataGap] = []
    covered: set[str] = set()
    for section, tables in SECTION_TABLES.items():
        codes = {table_gaps.get(t) for t in tables}
        if not tables or None in codes or len(codes) != 1:
            continue
        code = GapCode.SECTION_NOT_SUPPLIED if codes == {GapCode.TABLE_NOT_SUPPLIED} else GapCode.SECTION_EMPTY
        columns = tuple(sorted({c for t in tables for c in TABLE_DEPENDENCIES.get(t, ())}))
        gaps.append(DataGap(code, section, columns))
        covered.update(tables)
    gaps += [DataGap(code, table, TABLE_DEPENDENCIES[table]) for table, code in table_gaps.items() if table not in covered]
    return gaps


def structural_gap_for(data_gaps: list[dict[str, Any]], table: str) -> dict[str, Any] | None:
    """The gap that empties ``table`` — raised for the table itself or for its section."""
    section = next((s for s, tables in SECTION_TABLES.items() if table in tables), None)
    return next((g for g in data_gaps or [] if g.get("scope") in (table, section)), None)


def section_gap(data_gaps: list[dict[str, Any]], section: str) -> dict[str, Any] | None:
    """The gap that empties a whole section, or None."""
    return next((g for g in data_gaps or [] if g.get("scope") == section), None)
