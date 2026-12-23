"""
The tenant's EN/AR value catalogue — CDA's ``TenantCatalogue``, with this module's families
and the Arabic names the platform's value-names screen collects.

The report prints two kinds of name. *Platform vocabulary* (contact types, timeliness
and outcome labels, the channels the platform recognises, months) has a fixed English
name. *Tenant names* — the values the tenant records (the CRM service tag, departments,
channels, statuses, severities, staff) — have none this service could derive, and the
engine never translates or transliterates one (platform ruling of 2026-11-24, adopted
for both services on 2026-12-18 in place of Domain 01's whole-report rule).

This model is where the tenant gives them. A recorded value already in English (the
English half of an "English - عربي" value, or a value with no Arabic letter) keeps its
own English; any other recorded value takes its English from here or has none. A table
that prints a name with no English is withheld from the English report with a note —
the Arabic report is unchanged — and the bundle's ``english_tables_withheld`` warning
lists what to add, family by family.

The other direction is the same rule. A recorded value in English (TAMM exports English
channel values) prints in the Arabic report under the Arabic name the tenant gives here;
without one it keeps its own Arabic half, or the platform's name for a channel it
recognises, and otherwise has none: the Arabic report withholds the table that prints it
with a note, and leaves out the narrative that describes it.

An entry is CDA's string — the English name — or ``{"en": …, "ar": …}`` with either or
both. A tenant's Arabic name comes before the platform's own channel names.

Taxonomy names (``name_en`` on the taxonomy) and the SLA registry's ``name_en`` are not
catalogue families: they travel with their own reference lists.
"""
from __future__ import annotations

import unicodedata

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["CATALOGUE_FAMILIES", "TenantCatalogue", "ValueNames", "fold"]


def fold(value: object) -> str:
    """Fold a recorded value to the form the catalogue is keyed by: whitespace collapsed,
    case ignored, Unicode NFC — CDA's ``fold``. A declaration and the data are compared
    this one way only."""
    return unicodedata.normalize("NFC", " ".join(str(value).split())).casefold()


#: The recorded-value families, mapped to the universal columns each is drawn from.
CATALOGUE_FAMILIES: dict[str, tuple[str, ...]] = {
    "services": ("crm_service", "crm_service_group"),
    "departments": ("department",),
    "channels": ("channel",),
    "statuses": ("status",),
    "severities": ("severity",),
    "staff": ("owner", "resolved_by"),
}


class ValueNames(BaseModel):
    """A recorded value's names, in either language or both."""

    model_config = ConfigDict(extra="forbid")

    en: str | None = Field(default=None, description="The English name.")
    ar: str | None = Field(default=None, description="The Arabic name — for a value recorded in English.")


#: A catalogue entry: the English name (CDA's shape), or the names in either language.
Entry = str | ValueNames


class TenantCatalogue(BaseModel):
    """The names of each value the tenant records, by family.

    Keys are the values as they appear in the data; matching is whitespace-, case- and
    NFC-insensitive. An entry is the English name, or ``{en, ar}``; a blank name is
    ignored. A value with no English withholds the tables that print it from the English
    report; a value recorded in English with no Arabic, from the Arabic report.
    """

    services: dict[str, Entry] = Field(
        default_factory=dict,
        description="Recorded CRM service values (the service tag, ``crm_service``, and the CRM's main "
        "service, ``crm_service_group``), mapped to their names.",
    )
    departments: dict[str, Entry] = Field(
        default_factory=dict, description="Department values as recorded, mapped to their names."
    )
    channels: dict[str, Entry] = Field(
        default_factory=dict,
        description="Channel values as recorded, mapped to their names. The platform names the channels it "
        "recognises (phone, live chat, e-mail, …) in both languages; a name given here comes first.",
    )
    statuses: dict[str, Entry] = Field(
        default_factory=dict,
        description="Status values as recorded, mapped to their names. Accepted for CDA's shape: "
        "the report prints the platform's outcome names, never a recorded status.",
    )
    severities: dict[str, Entry] = Field(
        default_factory=dict, description="Severity values as recorded, mapped to their names."
    )
    staff: dict[str, Entry] = Field(
        default_factory=dict,
        description="Owner names as recorded, mapped to their spelling in the other language — only "
        "printed with agent-level reporting. Transliteration is the tenant's to give.",
    )

    def lookup(self, lang: str = "en") -> dict[str, str]:
        """Every name in ``lang``, flattened and keyed by folded value. Families say where a
        value belongs for the caller and for the warning; a printed label carries no family."""
        out: dict[str, str] = {}
        for family in CATALOGUE_FAMILIES:
            for recorded, entry in getattr(self, family).items():
                if isinstance(entry, str):   # CDA's shape: the English name
                    entry = ValueNames(en=entry)
                name = (getattr(entry, lang) or "").strip()
                if name:
                    out[fold(recorded)] = name
        return out
