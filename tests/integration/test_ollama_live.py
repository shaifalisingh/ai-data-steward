"""Real HTTP call to a real local Ollama server, real schema-constrained
response."""
from steward.glossary import generate_table_glossary
from steward.pii import classify_column_pii


def test_glossary_generation_against_real_table(customer_profile_table):
    result = generate_table_glossary(customer_profile_table)
    assert result.success is True
    assert result.data["business_description"]
    assert len(result.data["columns"]) > 0


def test_pii_classification_against_real_obvious_email_column(customer_profile_table):
    email_col = next(c for c in customer_profile_table.columns if c.column_name == "EMAIL_ADDRESS")
    result = classify_column_pii(customer_profile_table, email_col)
    assert result.success is True
    assert result.data["classifications"][0]["pii_category"] == "EMAIL"
