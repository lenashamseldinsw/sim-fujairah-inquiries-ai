"""
The tenant's EN/AR value catalogue — CDA's ``TenantCatalogue``, with this module's families.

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

Taxonomy names (``name_en`` on the taxonomy) and the SLA registry's ``name_en`` are not
catalogue families: they travel with their own reference lists.
"""
from __future__ import annotations

import unicodedata

from pydantic import BaseModel, Field

__all__ = ["CATALOGUE_FAMILIES", "TenantCatalogue", "fold"]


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


class TenantCatalogue(BaseModel):
    """English for each value the tenant records, by family.

    Keys are the values as they appear in the data; matching is whitespace-, case- and
    NFC-insensitive. An entry with a blank English is ignored. A family left empty
    withholds the tables that print its values from the English report.
    """

    services: dict[str, str] = Field(
        default_factory=dict,
        description="Recorded CRM service values (the service tag, ``crm_service``, and the CRM's main "
        "service, ``crm_service_group``), mapped to English.",
    )
    departments: dict[str, str] = Field(
        default_factory=dict, description="Department values as recorded, mapped to English."
    )
    channels: dict[str, str] = Field(
        default_factory=dict,
        description="Channel values as recorded, mapped to English. Only needed for a channel "
        "the platform does not recognise (phone, live chat, e-mail, … have fixed names).",
    )
    statuses: dict[str, str] = Field(
        default_factory=dict,
        description="Status values as recorded, mapped to English. Accepted for CDA's shape: "
        "the report prints the platform's outcome names, never a recorded status.",
    )
    severities: dict[str, str] = Field(
        default_factory=dict, description="Severity values as recorded, mapped to English."
    )
    staff: dict[str, str] = Field(
        default_factory=dict,
        description="Owner names as recorded, mapped to their English spelling — only "
        "printed with agent-level reporting. Transliteration is the tenant's to give.",
    )

    def lookup(self) -> dict[str, str]:
        """Every mapping, flattened and keyed by folded value. Families say where a value
        belongs for the caller and for the warning; a printed label carries no family."""
        return {
            fold(recorded): english.strip()
            for family in CATALOGUE_FAMILIES
            for recorded, english in getattr(self, family).items()
            if str(english).strip()
        }
