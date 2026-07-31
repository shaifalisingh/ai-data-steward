"""Prompt builders. Sample values are truncated per-value and per-column
to keep prompts bounded regardless of what introspect.py pulled back."""
from steward.models import TableMetadata

MAX_SAMPLE_VALUES_PER_COLUMN = 3
MAX_VALUE_CHARS = 120


def _fmt_sample(value) -> str:
    if value is None:
        return "NULL"
    text = str(value)
    return text[:MAX_VALUE_CHARS] + ("..." if len(text) > MAX_VALUE_CHARS else "")


def _column_block(table: TableMetadata) -> str:
    lines = []
    for col in table.columns:
        samples = ", ".join(_fmt_sample(v) for v in col.sample_values[:MAX_SAMPLE_VALUES_PER_COLUMN])
        samples = samples or "(no sample rows available)"
        lines.append(f"  - {col.column_name} ({col.data_type}): sample values = [{samples}]")
    return "\n".join(lines)


def glossary_prompt(table: TableMetadata) -> str:
    return (
        f"You are documenting a database table for a business data catalog.\n"
        f"Table: {table.database_name}.{table.schema_name}.{table.table_name}\n"
        f"Columns:\n{_column_block(table)}\n\n"
        f"Write a concise 1-2 sentence business description of what this table "
        f"represents, a short guess at its likely business domain, and a "
        f"1-sentence description for each column. Base your answer on the "
        f"column names and sample values shown above."
    )


def pii_classification_prompt_single_column(table: TableMetadata, column) -> str:
    """One column per call, deliberately -- see pii.py's classify_table_pii
    docstring for why: batching many columns into one call was found to
    make the model misassign categories to the wrong column_name (e.g. a
    NAME column labeled EMAIL) even at temperature=0. A single-column
    call still returns the same {"classifications": [...]} shape
    (one-item array) so callers don't need two different result shapes."""
    samples = ", ".join(_fmt_sample(v) for v in column.sample_values[:MAX_SAMPLE_VALUES_PER_COLUMN]) or "(no sample rows available)"
    return (
        f"You are a data privacy analyst classifying a single database column for PII.\n"
        f"Table: {table.database_name}.{table.schema_name}.{table.table_name}\n"
        f"Column: {column.column_name} ({column.data_type})\n"
        f"Sample values: [{samples}]\n\n"
        f"Classify this ONE column into exactly one PII category. Reason from BOTH "
        f"the column name AND the actual sample values -- a generically-named "
        f"column can still contain PII if its sample values look like an email, "
        f"phone number, national ID, or other identifying data (check the FORMAT "
        f"of the values carefully, e.g. a national ID is often digits-dash-digits-"
        f"dash-digits). A column whose name sounds sensitive but whose values are "
        f"clearly categorical/non-identifying (e.g. a status or tier column) is "
        f"NOT_PII. Return a one-item classifications array for this single column, "
        f"with column_name set to exactly \"{column.column_name}\"."
    )


def sql_example_prompt(table: TableMetadata, prior_error: str | None = None, real_columns: list[str] | None = None) -> str:
    base = (
        f"Write one example SELECT query a business analyst might run against "
        f"this table, useful for exploring or summarizing its data.\n"
        f"Table: {table.qualified_name}\n"
        f"Columns:\n{_column_block(table)}\n\n"
        f"Return a single valid Snowflake SQL SELECT statement (or a WITH ... "
        f"SELECT statement) using ONLY the exact column names listed above, and "
        f"a 1-sentence explanation of what it shows. Do not modify any data."
    )
    if prior_error:
        base += (
            f"\n\nYour previous attempt failed with this real Snowflake error: "
            f"{prior_error}\nThe exact, correctly-spelled column names are: "
            f"{real_columns}. Return a corrected query."
        )
    return base
