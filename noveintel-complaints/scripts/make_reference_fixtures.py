#!/usr/bin/env python
"""
Build the reference-period test fixtures from the BO's 3-References folder.

The fixtures the engine tests reproduce the expected figures on (BO, *Differences from
the Inquiries Implementation* v1.1 §9): each period's redacted CRM export, joined on
the case id to the delivered classification workbook's category — the frozen
label set. Only the structured columns and the label are kept; the free text is not
(the redacted exports still carry names inside it). The resolution text is reduced to
the duplicate and rejection keywords it contains, which is all the rejection-reason and
duplicate rules read, so the duplicate indicator is reproduced from the same words.

    uv run python scripts/make_reference_fixtures.py ~/Downloads/3-References

Writes ``tests/fixtures/reference_2025_labels.json.gz`` and
``tests/fixtures/reference_q1_2026_labels.json.gz``. Nothing here is imported by the
service.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from noveintel_complaints.models import canonical_key  # noqa: E402

PERIODS = {
    "2025": ("Sample Input - Fujairah Complaints 2025 (241 cases, redacted).xlsx", "Complaints Report 2025 (extracted)"),
    "q1_2026": ("Sample Input - Fujairah Complaints Q1 2026 (174 cases, redacted).xlsx", "Complaints Report Q1 2026 (extracted)"),
}
_FREE_TEXT = {"description", "resolution_text"}


def _keywords() -> list[str]:
    lists = json.loads((Path(__file__).resolve().parents[1] / "tests/fixtures/reference_lists_fujairah.json")
                       .read_text(encoding="utf-8"))
    words = ["مكرر", *lists["rejection_keywords"]]
    return sorted(set(words), key=len, reverse=True)


def build(root: Path, period: str) -> list[dict]:
    import pandas as pd

    export, report = PERIODS[period]
    cases = pd.read_excel(root / export, sheet_name="cases", dtype=str)
    labels = pd.read_excel(root / "Delivered reports (Fujairah Police)" / report / "تصنيف_الشكاوى.xlsx",
                           sheet_name="جميع الحالات", dtype=str)[["رقم_الطلب", "نوع_الشكوى"]]
    category = dict(zip(labels["رقم_الطلب"].str.strip(), labels["نوع_الشكوى"].str.strip()))
    words = _keywords()
    out = []
    for row in cases.to_dict(orient="records"):
        record: dict = {}
        for header, value in row.items():
            name = canonical_key(" ".join(str(header).split()))
            if value is None or (isinstance(value, float)) or str(value) == "nan":
                value = None
            if name == "resolution_text":
                text = value or ""
                value = " ".join(w for w in words if w in text)
            elif name == "description":
                value = ""
            record[name] = value
        record["label_category"] = category[str(record["case_id"]).strip()]
        out.append(record)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("references", type=Path, help="The BO's 3-References folder.")
    args = parser.parse_args()
    target = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
    target.mkdir(parents=True, exist_ok=True)
    for period in PERIODS:
        records = build(args.references, period)
        path = target / f"reference_{period}_labels.json.gz"
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump(records, fh, ensure_ascii=False)
        print(f"{path.name}: {len(records)} records")


if __name__ == "__main__":
    main()
