"""
PII classification: one Ollama call PER COLUMN, not batched per table.

Real bug found empirically: an earlier version batched all of a table's
columns into a single call (one "classifications" array covering every
column). At 10 columns, even with temperature=0, the model sometimes
misassigned a category to the wrong column_name -- e.g. FULL_NAME (an
obvious NAME column) came back labeled EMAIL, while a genuinely
NATIONAL_ID-shaped column (REF_CODE) came back NOT_PII. Isolated,
single-column calls with the same model got every unambiguous column
right in earlier testing. Since Ollama is free and local, the extra
round-trips cost nothing that matters -- PII correctness is worth more
than call count here, so this is a real fix, not just a documented
limitation.
"""
from steward import ollama_client
from steward.models import GenerationResult, TableMetadata
from steward.prompts import pii_classification_prompt_single_column
from steward.schemas import PII_CLASSIFICATION_SCHEMA


def classify_column_pii(table: TableMetadata, column) -> GenerationResult:
    prompt = pii_classification_prompt_single_column(table, column)
    return ollama_client.generate(prompt, PII_CLASSIFICATION_SCHEMA)


def classify_table_pii(table: TableMetadata) -> GenerationResult:
    """Returns the same {"classifications": [...]} shape a batched call
    would have, built up from per-column calls -- callers don't need to
    know classification happens one column at a time under the hood.
    A column whose classification call fails after all retries is
    skipped (not fabricated) -- if EVERY column fails, the whole table
    is reported as a failure."""
    all_classifications = []
    total_attempts = 0
    last_error = None

    for column in table.columns:
        result = classify_column_pii(table, column)
        total_attempts += result.attempts
        if result.success:
            all_classifications.extend(result.data["classifications"])
        else:
            last_error = f"{column.column_name}: {result.error}"

    if not all_classifications:
        return GenerationResult(success=False, error=last_error or "no columns to classify", attempts=total_attempts)
    return GenerationResult(success=True, data={"classifications": all_classifications}, attempts=total_attempts)


def classify_pii_for_tables(tables: list[TableMetadata]) -> dict[str, GenerationResult]:
    return {table.qualified_name: classify_table_pii(table) for table in tables}
