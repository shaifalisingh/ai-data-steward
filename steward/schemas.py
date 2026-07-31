"""
The 3 JSON Schemas passed as Ollama's `format` field -- verified directly
against gemma4:latest to produce clean, schema-conforming output on the
first try (not assumed from Ollama's docs). Always pass the full schema
dict, never bare `"format": "json"` -- unconstrained JSON mode still lets
the model ramble with multiple options/markdown, constrained schema mode
gives one clean answer.

PII_CATEGORIES is the single source of truth for the PII enum, reused
identically in sql/00_steward_meta.sql's CREATE TAG ... ALLOWED_VALUES list
(kept in sync by hand -- see that file's comment) and
sql/01_pii_playground.sql's ground-truth ladder.
"""
from steward.config import PII_CATEGORIES

GLOSSARY_SCHEMA = {
    "type": "object",
    "properties": {
        "business_description": {"type": "string"},
        "likely_domain": {"type": "string"},
        "columns": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "column_name": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["column_name", "description"],
            },
        },
    },
    "required": ["business_description", "columns"],
}

PII_CLASSIFICATION_SCHEMA = {
    "type": "object",
    "properties": {
        "classifications": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "column_name": {"type": "string"},
                    "pii_category": {"type": "string", "enum": PII_CATEGORIES},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    "reasoning": {"type": "string"},
                },
                "required": ["column_name", "pii_category", "confidence", "reasoning"],
            },
        },
    },
    "required": ["classifications"],
}

SQL_EXAMPLE_SCHEMA = {
    "type": "object",
    "properties": {
        "sql": {"type": "string"},
        "explanation": {"type": "string"},
    },
    "required": ["sql", "explanation"],
}
