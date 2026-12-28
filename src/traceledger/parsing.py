from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

HEADERS = (
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country",
)
# Official workbook uses these headings. Also accept UCI's published variable spellings.
ALIASES = {"InvoiceNo": "Invoice", "UnitPrice": "Price", "CustomerID": "Customer ID"}


def raw_cell(value):
    if isinstance(value, datetime | date):
        return {"type": type(value).__name__, "value": value.isoformat()}
    if value is None:
        return {"type": "null", "value": None}
    return {"type": type(value).__name__, "value": value}


def key(value) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    value = str(value).strip()
    return value or None


@dataclass
class Parsed:
    values: dict | None
    reasons: list[str]
    flags: list[str]


def normalize(row: dict) -> Parsed:
    reasons, flags = [], []
    invoice, stock, customer = (key(row.get(k)) for k in ("Invoice", "StockCode", "Customer ID"))
    if invoice is None:
        reasons.append("missing_invoice")
    if stock is None:
        reasons.append("missing_stock_code")
    if customer is None:
        flags.append("missing_customer")
    if not key(row.get("Description")):
        flags.append("missing_description")
    if invoice and invoice.lower().startswith("c"):
        flags.append("cancellation_code")
        reasons.append("unmatched_cancellation")
    quantity = None
    try:
        q = Decimal(str(row.get("Quantity")))
        if not q.is_finite() or q != q.to_integral_value() or abs(q) > 2**63 - 1:
            raise ValueError
        quantity = int(q)
        if quantity < 0:
            flags.append("negative_quantity")
            reasons.append("unsupported_negative_quantity")
        elif quantity == 0:
            reasons.append("zero_quantity")
    except (InvalidOperation, ValueError):
        reasons.append("invalid_quantity")
    price, amount = None, None
    try:
        price = Decimal(str(row.get("Price")))
        if not price.is_finite() or abs(price) >= Decimal("1e18"):
            raise ValueError
        if price <= 0:
            flags.append("unusual_price")
            reasons.append("non_positive_price")
        elif price >= Decimal("10000"):
            flags.append("unusual_price")
        if price != price.quantize(Decimal("0.000001")):
            reasons.append("unsupported_price_precision")
        if quantity is not None:
            with localcontext() as context:
                context.prec = 60
                amount = (price * quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if abs(amount) >= Decimal("1e24"):
                reasons.append("amount_overflow")
    except (InvalidOperation, ValueError):
        reasons.append("invalid_price")
    when = row.get("InvoiceDate")
    if isinstance(when, str):
        try:
            when = datetime.fromisoformat(when)
        except ValueError:
            when = None
    if not isinstance(when, datetime) or when.tzinfo is not None:
        reasons.append("invalid_invoice_date")
    if reasons:
        return Parsed(None, reasons, flags)
    return Parsed(
        {
            "invoice_number": invoice,
            "stock_code": stock,
            "description": key(row.get("Description")),
            "quantity": quantity,
            "unit_price": price,
            "amount_gbp": amount,
            "invoice_at": when,
            "customer_id": customer,
            "customer_status": "UNKNOWN" if customer is None else "KNOWN",
            "country": key(row.get("Country")),
            "currency": "GBP",
        },
        [],
        flags,
    )
