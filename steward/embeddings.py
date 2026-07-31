"""
Semantic search: table descriptions embedded via Ollama's nomic-embed-text
model (a dedicated embedding model -- gemma4:latest, the chat model used
everywhere else in this project, doesn't serve embeddings), stored as a
native Snowflake VECTOR(FLOAT, 768) column, searched via
VECTOR_COSINE_SIMILARITY -- entirely inside Snowflake, no separate vector
database. Verified live before building this: this account's Snowflake
edition supports the VECTOR type and VECTOR_COSINE_SIMILARITY.

"Which tables contain customer emails" becomes a real nearest-neighbor
search over real generated descriptions, not a keyword match.
"""
import requests

from steward import catalog_writeback as cw
from steward.config import ollama_base_url
from steward.models import TableMetadata

EMBEDDING_MODEL = "nomic-embed-text"
EMBEDDING_DIMS = 768


def embed_text(text: str, model: str = EMBEDDING_MODEL) -> list[float]:
    response = requests.post(
        f"{ollama_base_url()}/api/embed",
        json={"model": model, "input": text},
        timeout=60,
    )
    response.raise_for_status()
    return response.json()["embeddings"][0]


def embed_and_store_table(conn, table: TableMetadata, description: str) -> None:
    embedded_text = f"{table.database_name}.{table.schema_name}.{table.table_name}: {description}"
    vector = embed_text(embedded_text)
    cw.upsert_table_embedding(conn, table, embedded_text, vector, EMBEDDING_MODEL)


def embed_and_store_for_tables(conn, tables: list[TableMetadata], glossary_results: dict) -> int:
    count = 0
    for table in tables:
        g = glossary_results.get(table.qualified_name)
        if g and g.success:
            embed_and_store_table(conn, table, g.data["business_description"])
            count += 1
    return count


def _vector_literal(embedding: list[float]) -> str:
    for x in embedding:
        if not isinstance(x, (int, float)) or x != x or x in (float("inf"), float("-inf")):
            raise ValueError(f"Refusing to build a VECTOR literal from a non-finite value: {x!r}")
    return "[" + ",".join(str(x) for x in embedding) + "]"


def semantic_search(conn, query: str, limit: int = 10) -> list[dict]:
    query_vector = embed_text(query)
    vector_literal = _vector_literal(query_vector)
    cur = conn.cursor()
    try:
        cur.execute(
            f"SELECT database_name, schema_name, table_name, embedded_text, "
            f"VECTOR_COSINE_SIMILARITY(embedding, {vector_literal}::VECTOR(FLOAT, {EMBEDDING_DIMS})) AS similarity "
            f"FROM STEWARD_META.CATALOG.TABLE_EMBEDDINGS "
            f"ORDER BY similarity DESC LIMIT {int(limit)}"
        )
        rows = cur.fetchall()
    finally:
        cur.close()
    return [{"database": r[0], "schema": r[1], "table": r[2], "text": r[3], "similarity": float(r[4])} for r in rows]
