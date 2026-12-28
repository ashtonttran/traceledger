import hashlib
import json
from pathlib import Path

UCI_CITATION = (
    "Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning Repository. "
    "https://doi.org/10.24432/C5CG6D"
)
UCI_LICENSE = "CC BY 4.0 https://creativecommons.org/licenses/by/4.0/"
SYNTHETIC_CITATION = "TraceLedger seeded synthetic fixture; not historical transactions"
RULES_VERSION = "source-v1"
TRANSFORMATION_NOTICE = (
    "TraceLedger parses GBP values with decimal arithmetic and rounds line amounts half-up to "
    "pence. Missing customers remain UNKNOWN; ambiguous returns and invalid values "
    "are quarantined. Repeated source rows are preserved. No fulfillment, payment, "
    "approval or GL history is inferred."
)


def canonical_json(value) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def digest(value) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def line_id(file_sha256: str, sheet: str, row: int) -> str:
    return digest([file_sha256, sheet, row])
