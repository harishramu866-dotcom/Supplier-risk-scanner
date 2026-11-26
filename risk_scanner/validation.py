"""Schema validation for the SupplierRiskReport JSON shape."""

import json
from pathlib import Path

import jsonschema

from risk_scanner.scoring import CATEGORY_NAMES

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "risk_report.schema.json"


def load_schema(schema_path: Path = SCHEMA_PATH) -> dict:
    with open(schema_path, "r", encoding="utf-8") as f:
        return json.load(f)


def validate_report(report: dict, schema: dict | None = None) -> None:
    """Raises jsonschema.ValidationError if `report` doesn't match the schema."""
    jsonschema.validate(instance=report, schema=schema or load_schema())


def is_valid_report(report: dict, schema: dict | None = None) -> bool:
    try:
        validate_report(report, schema)
        return True
    except jsonschema.ValidationError:
        return False


def validate_category_result(category_result: dict, schema: dict | None = None) -> None:
    """Raises jsonschema.ValidationError if a single category's {status, findings} doesn't match."""
    schema = schema or load_schema()
    jsonschema.validate(instance=category_result, schema=schema["definitions"]["category"])


def is_valid_category_result(category_result: dict, schema: dict | None = None) -> bool:
    try:
        validate_category_result(category_result, schema)
        return True
    except jsonschema.ValidationError:
        return False


def findings_schema(schema: dict | None = None) -> dict:
    """The part of the report the researcher fills in: the five categories plus identity_check.

    Built from risk_report.schema.json with the category $refs inlined, so it can be used
    directly as a tool input schema and as the validator for what the tool is called with.
    """
    schema = schema or load_schema()
    category = schema["definitions"]["category"]
    categories = {**schema["properties"]["categories"], "properties": {name: category for name in CATEGORY_NAMES}}
    return {
        "type": "object",
        "properties": {"categories": categories, "identity_check": schema["properties"]["identity_check"]},
        "required": ["categories", "identity_check"],
        "additionalProperties": False,
    }


def findings_errors(payload, schema: dict | None = None, limit: int = 10) -> list[str]:
    """Plain-language schema problems with a submit_findings input, at most `limit` of them."""
    validator = jsonschema.Draft7Validator(findings_schema(schema))
    errors = sorted(validator.iter_errors(payload), key=lambda e: [str(part) for part in e.absolute_path])
    return [
        f"{'/'.join(str(part) for part in e.absolute_path) or '(top level)'}: {e.message[:300]}"
        for e in errors[:limit]
    ]
