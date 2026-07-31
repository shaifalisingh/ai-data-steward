"""Business-glossary generation: table + column descriptions, one Ollama
call per table (batches columns to cut round-trips)."""
from steward import ollama_client
from steward.models import GenerationResult, TableMetadata
from steward.prompts import glossary_prompt
from steward.schemas import GLOSSARY_SCHEMA


def generate_table_glossary(table: TableMetadata) -> GenerationResult:
    return ollama_client.generate(glossary_prompt(table), GLOSSARY_SCHEMA)


def generate_glossary_for_tables(tables: list[TableMetadata]) -> dict[str, GenerationResult]:
    """Returns {table.qualified_name: GenerationResult}. Callers (writeback)
    are responsible for skipping tables where success=False -- never write
    a fabricated placeholder description in place of a real failure."""
    return {table.qualified_name: generate_table_glossary(table) for table in tables}
