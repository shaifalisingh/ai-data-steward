"""Pure: the 3 JSON Schema dicts are structurally valid, and example
valid/invalid payloads pass/fail against them correctly."""
import jsonschema
import pytest

from steward.schemas import GLOSSARY_SCHEMA, PII_CLASSIFICATION_SCHEMA, SQL_EXAMPLE_SCHEMA


@pytest.mark.parametrize("schema", [GLOSSARY_SCHEMA, PII_CLASSIFICATION_SCHEMA, SQL_EXAMPLE_SCHEMA])
def test_schema_itself_is_valid(schema):
    jsonschema.Draft7Validator.check_schema(schema)


def test_glossary_schema_accepts_valid_payload():
    payload = {
        "business_description": "Stores customer records.",
        "likely_domain": "CRM",
        "columns": [{"column_name": "id", "description": "Primary key."}],
    }
    jsonschema.validate(payload, GLOSSARY_SCHEMA)


def test_glossary_schema_rejects_missing_required_field():
    payload = {"likely_domain": "CRM", "columns": []}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(payload, GLOSSARY_SCHEMA)


def test_pii_schema_accepts_valid_enum_value():
    payload = {"classifications": [{"column_name": "email", "pii_category": "EMAIL", "confidence": 0.9, "reasoning": "looks like an email"}]}
    jsonschema.validate(payload, PII_CLASSIFICATION_SCHEMA)


def test_pii_schema_rejects_invalid_enum_value():
    payload = {"classifications": [{"column_name": "email", "pii_category": "MADE_UP_CATEGORY", "confidence": 0.9, "reasoning": "x"}]}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(payload, PII_CLASSIFICATION_SCHEMA)


def test_pii_schema_rejects_confidence_out_of_range():
    payload = {"classifications": [{"column_name": "email", "pii_category": "EMAIL", "confidence": 1.5, "reasoning": "x"}]}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(payload, PII_CLASSIFICATION_SCHEMA)


def test_sql_example_schema_accepts_valid_payload():
    jsonschema.validate({"sql": "SELECT 1", "explanation": "test"}, SQL_EXAMPLE_SCHEMA)


def test_sql_example_schema_rejects_missing_sql():
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"explanation": "test"}, SQL_EXAMPLE_SCHEMA)
