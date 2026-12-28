from datetime import datetime
from decimal import Decimal

import pytest

from traceledger.parsing import normalize, raw_cell
from traceledger.provenance import digest, line_id


@pytest.fixture
def row():
    return {
        "Invoice": "000001",
        "StockCode": "SKU1",
        "Description": "SIMULATED",
        "Quantity": 3,
        "Price": "0.335",
        "InvoiceDate": datetime(2010, 1, 1),
        "Customer ID": "00002",
        "Country": "UK",
    }


def test_decimal_rounding_and_text_keys(row):
    parsed = normalize(row)
    assert parsed.reasons == []
    assert parsed.values["amount_gbp"] == Decimal("1.01")
    assert parsed.values["invoice_number"] == "000001"
    assert parsed.values["customer_id"] == "00002"


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("Invoice", None, "missing_invoice"),
        ("StockCode", "", "missing_stock_code"),
        ("Quantity", 1.5, "invalid_quantity"),
        ("Quantity", "NaN", "invalid_quantity"),
        ("Quantity", "Infinity", "invalid_quantity"),
        ("Quantity", 2**64, "invalid_quantity"),
        ("Quantity", 0, "zero_quantity"),
        ("Quantity", -1, "unsupported_negative_quantity"),
        ("Price", None, "invalid_price"),
        ("Price", "NaN", "invalid_price"),
        ("Price", "Infinity", "invalid_price"),
        ("Price", -1, "non_positive_price"),
        ("Price", 0, "non_positive_price"),
        ("Price", "0.1234567", "unsupported_price_precision"),
        ("Price", "1e18", "invalid_price"),
        ("InvoiceDate", "garbage", "invalid_invoice_date"),
        ("InvoiceDate", "2010-01-01T00:00:00+00:00", "invalid_invoice_date"),
        ("Invoice", "c123", "unmatched_cancellation"),
        ("Invoice", "C123", "unmatched_cancellation"),
    ],
)
def test_invalid_or_ambiguous_values_quarantined(row, field, value, reason):
    row[field] = value
    parsed = normalize(row)
    assert parsed.values is None
    assert reason in parsed.reasons


def test_unknown_customer_retained(row):
    row["Customer ID"] = None
    parsed = normalize(row)
    assert parsed.values["customer_status"] == "UNKNOWN"
    assert parsed.values["customer_id"] is None
    assert "missing_customer" in parsed.flags


def test_iso_date_and_integral_excel_id(row):
    row["InvoiceDate"] = "2010-01-01T12:00:00"
    row["Customer ID"] = 123.0
    assert normalize(row).values["customer_id"] == "123"


def test_large_amount_quarantined_without_overflow(row):
    row.update(Quantity=2**63 - 1, Price="999999999999999999")
    assert "amount_overflow" in normalize(row).reasons


def test_raw_types_and_stable_identity():
    assert raw_cell("0001") == {"type": "str", "value": "0001"}
    assert raw_cell(datetime(2010, 1, 1))["value"] == "2010-01-01T00:00:00"
    assert digest({"b": 1, "a": 2}) == digest({"a": 2, "b": 1})
    assert line_id("a" * 64, "A", 2) != line_id("a" * 64, "A", 3)
    assert line_id("a" * 64, "A", 2) != line_id("a" * 64, "B", 2)
    assert line_id("a" * 64, "A", 2) != line_id("b" * 64, "A", 2)
