"""Pure: prompt builders produce expected content given fixture
TableMetadata, including sample-row truncation."""
from steward.models import ColumnMetadata, TableMetadata
from steward.prompts import (
    MAX_SAMPLE_VALUES_PER_COLUMN,
    MAX_VALUE_CHARS,
    glossary_prompt,
    pii_classification_prompt_single_column,
    sql_example_prompt,
)


def _table(columns=None) -> TableMetadata:
    return TableMetadata(
        database_name="DB", schema_name="SCHEMA", table_name="CUSTOMERS",
        table_type="BASE TABLE", row_count=10, existing_comment=None,
        columns=columns or [
            ColumnMetadata(column_name="EMAIL", data_type="TEXT", ordinal_position=1,
                            is_nullable=True, sample_values=["a@example.com", "b@example.com"]),
        ],
    )


def test_glossary_prompt_includes_table_and_column_names():
    prompt = glossary_prompt(_table())
    assert "DB.SCHEMA.CUSTOMERS" in prompt
    assert "EMAIL" in prompt
    assert "a@example.com" in prompt


def test_pii_prompt_instructs_reasoning_from_values_not_just_names():
    table = _table()
    prompt = pii_classification_prompt_single_column(table, table.columns[0])
    assert "sample values" in prompt.lower()
    assert "EMAIL" in prompt


def test_pii_prompt_covers_exactly_one_column_at_a_time():
    """The whole point of the per-column redesign -- see pii.py's
    module docstring for the real bug this fixes."""
    table = _table(columns=[
        ColumnMetadata(column_name="FULL_NAME", data_type="TEXT", ordinal_position=1, is_nullable=True, sample_values=["Alice"]),
        ColumnMetadata(column_name="EMAIL", data_type="TEXT", ordinal_position=2, is_nullable=True, sample_values=["a@example.com"]),
    ])
    prompt = pii_classification_prompt_single_column(table, table.columns[0])
    assert "FULL_NAME" in prompt
    assert prompt.count("Column:") == 1


def test_sample_values_truncated_to_max_per_column():
    many_values = [f"value{i}" for i in range(10)]
    col = ColumnMetadata(column_name="X", data_type="TEXT", ordinal_position=1, is_nullable=True, sample_values=many_values)
    prompt = glossary_prompt(_table(columns=[col]))
    assert prompt.count("value") <= MAX_SAMPLE_VALUES_PER_COLUMN + 2  # +2 for "value" appearing in prose


def test_long_sample_value_truncated_to_max_chars():
    long_value = "x" * 500
    col = ColumnMetadata(column_name="X", data_type="TEXT", ordinal_position=1, is_nullable=True, sample_values=[long_value])
    prompt = glossary_prompt(_table(columns=[col]))
    assert "x" * (MAX_VALUE_CHARS + 1) not in prompt
    assert "..." in prompt


def test_null_sample_value_rendered_as_null_not_python_none():
    col = ColumnMetadata(column_name="X", data_type="TEXT", ordinal_position=1, is_nullable=True, sample_values=[None])
    prompt = glossary_prompt(_table(columns=[col]))
    assert "NULL" in prompt
    assert "None" not in prompt


def test_no_sample_rows_handled_gracefully():
    col = ColumnMetadata(column_name="X", data_type="TEXT", ordinal_position=1, is_nullable=True, sample_values=[])
    prompt = glossary_prompt(_table(columns=[col]))
    assert "no sample rows available" in prompt


def test_sql_example_prompt_includes_qualified_name_and_columns():
    prompt = sql_example_prompt(_table())
    assert '"DB"."SCHEMA"."CUSTOMERS"' in prompt
    assert "EMAIL" in prompt


def test_sql_example_retry_prompt_includes_error_and_real_columns():
    prompt = sql_example_prompt(_table(), prior_error="column FOO does not exist", real_columns=["EMAIL"])
    assert "column FOO does not exist" in prompt
    assert "EMAIL" in prompt
