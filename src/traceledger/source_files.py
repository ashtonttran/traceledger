"""Streaming source readers and explicit mappings into the existing canonical fields."""

import csv
import re
from contextlib import contextmanager
from itertools import islice

from openpyxl import load_workbook

from traceledger.parsing import HEADERS, normalize, raw_cell
from traceledger.provenance import digest

MAPPING_VERSION = "columns-v1"
REQUIRED = {"Invoice", "StockCode", "Quantity", "InvoiceDate", "Price"}
LABELS = dict(
    zip(
        HEADERS,
        (
            "Invoice ID",
            "Product Code",
            "Description",
            "Quantity",
            "Transaction Date",
            "Unit Price (GBP)",
            "Customer ID",
            "Country",
        ),
        strict=True,
    )
)
ALIASES = {
    "Invoice": ("invoice", "invoiceno", "invoiceid", "invoicenumber", "ordernumber"),
    "StockCode": ("stockcode", "productcode", "productid"),
    "Description": ("description", "productdescription"),
    "Quantity": ("quantity", "unitssold"),
    "InvoiceDate": ("invoicedate", "transactiondate", "createdat"),
    "Price": ("price", "unitprice"),
    "Customer ID": ("customerid", "customercode"),
    "Country": ("country",),
}


class CSVSheet:
    title = "CSV"
    max_row = None

    def __init__(self, path):
        self.path = path

    def iter_rows(self, values_only=True):
        try:
            with self.path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream, strict=True)
                width = None
                for ordinal, row in enumerate(reader, 1):
                    if any("\x00" in value for value in row):
                        raise ValueError(f"CSV record {ordinal} contains unsupported null bytes")
                    if width is None:
                        width = len(row)
                    if len(row) != width:
                        raise ValueError(
                            f"CSV record {ordinal} has {len(row)} fields; expected {width}"
                        )
                    yield tuple(row)
        except UnicodeDecodeError:
            raise ValueError("CSV must use UTF-8 or UTF-8 with BOM encoding") from None
        except csv.Error:
            raise ValueError(
                "Malformed CSV: check quoting, delimiters, and field size (131072 chars maximum)"
            ) from None


@contextmanager
def open_source(path):
    if path.suffix.lower() == ".csv":

        class CSVBook:
            worksheets = [CSVSheet(path)]
            custom_doc_props = []

        yield CSVBook()
    elif path.suffix.lower() == ".xlsx":
        try:
            book = load_workbook(path, read_only=True, data_only=False)
        except Exception:
            raise ValueError("Upload a valid, unencrypted .xlsx workbook") from None
        try:
            yield book
        finally:
            book.close()
    else:
        raise ValueError("Choose a .csv or .xlsx file; other formats are unsupported")


def header_names(header):
    if not header or len(header) > 128:
        raise ValueError("Source requires between 1 and 128 named columns")
    names = [str(v) if v is not None else "" for v in header]
    if any(not name.strip() or len(name) > 200 for name in names) or len(set(names)) != len(names):
        raise ValueError("Source column names must be nonempty, unique, and at most 200 characters")
    return names


def automatic_mapping(names):
    compact = {name: re.sub(r"[^a-z0-9]", "", name.lower()) for name in names}
    result = {}
    for field, aliases in ALIASES.items():
        matches = [name for name, value in compact.items() if value in aliases]
        result[field] = matches[0] if len(matches) == 1 else None
    return result


def mapping_errors(names, mapping):
    errors = []
    if set(mapping) - set(HEADERS):
        errors.append("Unknown canonical transaction fields")
    used = []
    for field in HEADERS:
        source = mapping.get(field)
        if source is None:
            if field in REQUIRED:
                errors.append(f"Missing required mapping: {LABELS[field]}")
        elif source not in names:
            errors.append(f"Unknown source column for {LABELS[field]}")
        else:
            used.append(source)
    if len(used) != len(set(used)):
        errors.append("A source column cannot map to more than one transaction field")
    return errors


def mapped_row(raw, mapping):
    return {field: raw.get(mapping.get(field)) for field in HEADERS}


def normalize_mapped(raw, mapping):
    parsed = normalize(mapped_row(raw, mapping))
    for name, value in raw.items():
        if re.sub(r"[^a-z0-9]", "", name.lower()) in {"currency", "currencycode"}:
            if value is not None and str(value).strip() and str(value).strip().upper() != "GBP":
                parsed.values = None
                parsed.reasons.append("unsupported_source_currency")
    return parsed


def preview_file(path, mapping=None):
    sheets, effective, errors = [], {}, []
    with open_source(path) as book:
        if len(book.worksheets) > 32:
            raise ValueError("Mapping preview supports at most 32 worksheets")
        for sheet in book.worksheets:
            rows = sheet.iter_rows(values_only=True)
            names = header_names(next(rows, None))
            selected = automatic_mapping(names) if mapping is None else mapping.get(sheet.title, {})
            selected = {**dict.fromkeys(HEADERS), **selected}
            issues = mapping_errors(names, selected)
            errors.extend(f"{sheet.title}: {issue}" for issue in issues)
            effective[sheet.title] = selected
            samples = []
            for ordinal, values in enumerate(islice(rows, 10), 2):
                raw = dict(zip(names, values, strict=True))
                parsed = normalize_mapped(raw, selected) if not issues else None
                normalized = dict(parsed.values) if parsed and parsed.values is not None else None
                if normalized is not None:
                    normalized["quantity"] = str(normalized["quantity"])
                samples.append(
                    {
                        "row_ordinal": ordinal,
                        "original": {
                            k: {**raw_cell(v), "value": str(v)}
                            if isinstance(v, int | float) and not isinstance(v, bool)
                            else raw_cell(v)
                            for k, v in raw.items()
                        },
                        "normalized": normalized,
                        "errors": parsed.reasons if parsed else issues,
                        "flags": parsed.flags if parsed else [],
                    }
                )
            sheets.append({"name": sheet.title, "columns": names, "rows": samples})
        if mapping is not None and set(mapping) != set(effective):
            errors.append("Mappings must identify every worksheet exactly once")
        if not any(sheet["rows"] for sheet in sheets):
            errors.append("No source data records were found")
    return {
        "mapping_version": MAPPING_VERSION,
        "fields": [{"name": k, "label": LABELS[k], "required": k in REQUIRED} for k in HEADERS],
        "column_mapping": effective,
        "sheets": sheets,
        "mapping_errors": errors,
        "mapping_digest": digest(effective),
    }
