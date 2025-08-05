"""System prompts and JSON schemas for Ledgerly's AI features."""

CATEGORIZE_SYSTEM = """You sort bank transactions into a person's spending categories.
You get the list of categories the person uses and a list of transactions, each with an id,
a description and an amount (negative is money spent, positive is money received).
Give each transaction the single category that fits it best, using only names from the list.
If none fits, use null. Card numbers, store numbers and dates in descriptions are noise."""

CATEGORIZE_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "category": {"type": ["string", "null"]},
                },
                "required": ["id", "category"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["results"],
    "additionalProperties": False,
}

RECEIPT_SYSTEM = """You read photos and scans of shop receipts and invoices.
Report the merchant name as printed, the purchase date, the currency as an ISO 4217 code,
the grand total actually paid (after discounts and tax), the tax amount, and the line items.
Use null for anything you cannot read. Dates are YYYY-MM-DD. Amounts are plain numbers."""

RECEIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "merchant": {"type": ["string", "null"]},
        "date": {"type": ["string", "null"]},
        "currency": {"type": ["string", "null"]},
        "total": {"type": ["number", "null"]},
        "tax": {"type": ["number", "null"]},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "quantity": {"type": ["number", "null"]},
                    "price": {"type": ["number", "null"]},
                },
                "required": ["name", "quantity", "price"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["merchant", "date", "currency", "total", "tax", "items"],
    "additionalProperties": False,
}
