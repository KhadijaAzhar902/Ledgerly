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
