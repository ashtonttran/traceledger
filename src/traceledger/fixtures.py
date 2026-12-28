"""Versioned seeded source fixtures only; no downstream business simulation in Phase 1."""

import random
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from openpyxl import Workbook
from openpyxl.packaging.custom import StringProperty

from traceledger.parsing import HEADERS

FIXTURE_VERSION = "synthetic-source-v1"


def make_fixture(path: Path, seed: int = 42):
    rng = random.Random(seed)
    book = Workbook()
    book.custom_doc_props.append(
        StringProperty(name="TraceLedgerFixtureVersion", value=FIXTURE_VERSION)
    )
    book.custom_doc_props.append(StringProperty(name="TraceLedgerFixtureSeed", value=str(seed)))
    sheet = book.active
    sheet.title = "SYNTHETIC_A"
    sheet.append(HEADERS)
    when = datetime(2010, 1, 2, 12, 0)
    good = ["SYN-0001", "SYN-SKU1", "SIMULATED widget", 3, when, "0.335", "SYN-C1", "UK"]
    sheet.append(good)
    sheet.append(good)  # legitimate repeated line; distinct physical lineage
    sheet.append(["SYN-0002", "SYN-SKU2", None, 1, when, "2.50", None, "UK"])
    sheet.append(["cSYN-0001", "SYN-SKU1", "SIMULATED return", -1, when, "0.335", "SYN-C1", "UK"])
    sheet.append(["SYN-0003", "SYN-SKU3", "SIMULATED free", 1, when, 0, "SYN-C2", "UK"])
    sheet.append([None, "SYN-SKU4", "SIMULATED missing key", 1, when, 1, "SYN-C2", "UK"])
    sheet = book.create_sheet("SYNTHETIC_B")
    sheet.append(HEADERS)
    sheet.append(
        ["SYN-0004", "SYN-SKU5", "SIMULATED invalid date", 1, "bad-date", 1, "SYN-C2", "UK"]
    )
    sheet.append(["SYN-0005", "SYN-SKU6", "SIMULATED negative", -2, when, 2, "SYN-C2", "UK"])
    sheet.append(["SYN-0006", "SYN-SKU7", "SIMULATED unusual", 1, when, 10000, "SYN-C2", "UK"])
    sheet.append(
        [
            "SYN-0007",
            "SYN-SKU8",
            "SIMULATED seeded",
            rng.randint(1, 9),
            when,
            str(Decimal(rng.randint(10, 99)) / Decimal(100)),
            "SYN-C3",
            "UK",
        ]
    )
    book.properties.created = book.properties.modified = datetime(2000, 1, 1)
    buffer = BytesIO()
    book.save(buffer)
    book.close()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Normalize XLSX ZIP metadata so same seed + dependency lock yields identical file hash.
    with ZipFile(buffer) as source, ZipFile(path, "w", ZIP_DEFLATED) as target:
        for name in sorted(source.namelist()):
            item = ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))
            item.compress_type = ZIP_DEFLATED
            content = source.read(name)
            if name == "docProps/core.xml":
                import re

                content = re.sub(
                    rb"<dcterms:modified[^>]*>.*?</dcterms:modified>",
                    b'<dcterms:modified xmlns:dcterms="http://purl.org/dc/terms/" '
                    b'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
                    b'xsi:type="dcterms:W3CDTF">2000-01-01T00:00:00Z</dcterms:modified>',
                    content,
                )
            target.writestr(item, content)
