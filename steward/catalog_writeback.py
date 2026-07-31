"""
Writes generated metadata back into Snowflake two ways:
- COMMENT ON TABLE/COLUMN for descriptions -- native, visible in
  Snowsight/SHOW TABLES/INFORMATION_SCHEMA directly, no custom infra
  needed to see them.
- CREATE TAG + SET TAG for PII category only -- the right native
  mechanism for a short, ALLOWED_VALUES-constrained governance value,
  and the natural on-ramp to masking policies later.
Everything a tag value can't hold (confidence, reasoning, generated SQL,
owner recommendations) goes into STEWARD_META.CATALOG.* tracking tables,
idempotent via DELETE (scoped per table) + INSERT.

Never GRANT OWNERSHIP anywhere -- "recommended owner" is metadata, never
a real privilege transfer.
"""
import uuid
from datetime import datetime, timezone

from steward.config import PII_CATEGORIES
from steward.introspect import is_safe_identifier
from steward.models import OwnerRecommendation, SqlExampleResult, TableMetadata

COMMENT_MAX_CHARS = 2000
TAG_QUALIFIED_NAME = "STEWARD_META.TAGS.PII_CATEGORY"


def escape_sql_string(text: str) -> str:
    """Doubles single quotes, collapses internal whitespace/newlines to a
    single space, truncates at Snowflake's comment length limit with a
    visible marker if hit."""
    collapsed = " ".join((text or "").split())
    escaped = collapsed.replace("'", "''")
    if len(escaped) > COMMENT_MAX_CHARS:
        marker = "...(truncated)"
        escaped = escaped[: COMMENT_MAX_CHARS - len(marker)] + marker
    return escaped


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def write_table_comment(conn, table: TableMetadata, description: str) -> None:
    cur = conn.cursor()
    try:
        cur.execute(f"COMMENT ON TABLE {table.qualified_name} IS '{escape_sql_string(description)}'")
    finally:
        cur.close()


def write_column_comment(conn, table: TableMetadata, column_name: str, description: str) -> None:
    if not is_safe_identifier(column_name):
        raise ValueError(f"Unsafe column identifier: {column_name!r}")
    qualified_column = f'{table.qualified_name}."{column_name}"'
    cur = conn.cursor()
    try:
        cur.execute(f"COMMENT ON COLUMN {qualified_column} IS '{escape_sql_string(description)}'")
    finally:
        cur.close()


def apply_pii_tag(conn, table: TableMetadata, column_name: str, pii_category: str) -> None:
    if pii_category not in PII_CATEGORIES:
        raise ValueError(f"Unknown PII category: {pii_category!r}")
    if not is_safe_identifier(column_name):
        raise ValueError(f"Unsafe column identifier: {column_name!r}")
    cur = conn.cursor()
    try:
        cur.execute(
            f'ALTER TABLE {table.qualified_name} MODIFY COLUMN "{column_name}" '
            f"SET TAG {TAG_QUALIFIED_NAME} = '{pii_category}'"
        )
    finally:
        cur.close()


def unset_pii_tag(conn, table: TableMetadata, column_name: str) -> None:
    """Real bug found via the web UI: a column reclassified from PII to
    NOT_PII across runs kept its stale tag in Snowflake forever, because
    writeback only ever called apply_pii_tag() (never unset), so a
    column's *live* tag could silently disagree with its own current
    row in COLUMN_METADATA. UNSET TAG on a column that never had the tag
    set is a safe no-op (verified live), so this is always safe to call."""
    if not is_safe_identifier(column_name):
        raise ValueError(f"Unsafe column identifier: {column_name!r}")
    cur = conn.cursor()
    try:
        cur.execute(f'ALTER TABLE {table.qualified_name} MODIFY COLUMN "{column_name}" UNSET TAG {TAG_QUALIFIED_NAME}')
    finally:
        cur.close()


def upsert_table_metadata(conn, table: TableMetadata, description: str, likely_domain: str, model: str) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            "DELETE FROM STEWARD_META.CATALOG.TABLE_METADATA "
            "WHERE database_name=%s AND schema_name=%s AND table_name=%s",
            (table.database_name, table.schema_name, table.table_name),
        )
        cur.execute(
            "INSERT INTO STEWARD_META.CATALOG.TABLE_METADATA "
            "(database_name, schema_name, table_name, business_description, likely_domain, generated_at, generation_model) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (table.database_name, table.schema_name, table.table_name, description, likely_domain, _now(), model),
        )
        conn.commit()
    finally:
        cur.close()


def upsert_column_metadata(
    conn, table: TableMetadata, column_name: str, description: str,
    pii_category: str, pii_confidence: float, pii_reasoning: str, model: str,
) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            "DELETE FROM STEWARD_META.CATALOG.COLUMN_METADATA "
            "WHERE database_name=%s AND schema_name=%s AND table_name=%s AND column_name=%s",
            (table.database_name, table.schema_name, table.table_name, column_name),
        )
        cur.execute(
            "INSERT INTO STEWARD_META.CATALOG.COLUMN_METADATA "
            "(database_name, schema_name, table_name, column_name, description, pii_category, "
            "pii_confidence, pii_reasoning, generated_at, generation_model) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (table.database_name, table.schema_name, table.table_name, column_name, description,
             pii_category, pii_confidence, pii_reasoning, _now(), model),
        )
        conn.commit()
    finally:
        cur.close()


def upsert_owner_recommendation(conn, rec: OwnerRecommendation) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            "DELETE FROM STEWARD_META.CATALOG.OWNER_RECOMMENDATIONS "
            "WHERE database_name=%s AND schema_name=%s AND table_name=%s",
            (rec.database_name, rec.schema_name, rec.table_name),
        )
        cur.execute(
            "INSERT INTO STEWARD_META.CATALOG.OWNER_RECOMMENDATIONS "
            "(database_name, schema_name, table_name, recommended_owner, access_count_90d, "
            "distinct_queries_90d, total_distinct_users_90d, caveat, computed_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (rec.database_name, rec.schema_name, rec.table_name, rec.recommended_owner,
             rec.access_count_90d, rec.distinct_queries_90d, rec.total_distinct_users_90d, rec.caveat, _now()),
        )
        conn.commit()
    finally:
        cur.close()


def upsert_readiness_score(conn, table: TableMetadata, readiness: dict) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            "DELETE FROM STEWARD_META.CATALOG.READINESS_SCORES "
            "WHERE database_name=%s AND schema_name=%s AND table_name=%s",
            (table.database_name, table.schema_name, table.table_name),
        )
        cur.execute(
            "INSERT INTO STEWARD_META.CATALOG.READINESS_SCORES "
            "(database_name, schema_name, table_name, has_description, pii_coverage, has_owner, sql_validated, readiness_score, computed_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (table.database_name, table.schema_name, table.table_name, readiness["has_description"],
             readiness["pii_coverage"], readiness["has_owner"], readiness["sql_validated"],
             readiness["readiness_score"], _now()),
        )
        conn.commit()
    finally:
        cur.close()


def upsert_table_embedding(conn, table: TableMetadata, embedded_text: str, embedding: list[float], model: str) -> None:
    # snowflake-connector-python has no native VECTOR bind parameter, so
    # this builds the literal by hand -- every value is validated as a
    # finite float first (defense in depth: these come from a model, not
    # literally user input, but the same identifier-safety discipline
    # used elsewhere in this project applies here too, not just to SQL identifiers).
    for x in embedding:
        if not isinstance(x, (int, float)) or x != x or x in (float("inf"), float("-inf")):
            raise ValueError(f"Refusing to build a VECTOR literal from a non-finite value: {x!r}")

    cur = conn.cursor()
    try:
        cur.execute(
            "DELETE FROM STEWARD_META.CATALOG.TABLE_EMBEDDINGS "
            "WHERE database_name=%s AND schema_name=%s AND table_name=%s",
            (table.database_name, table.schema_name, table.table_name),
        )
        vector_literal = "[" + ",".join(str(x) for x in embedding) + "]"
        cur.execute(
            f"INSERT INTO STEWARD_META.CATALOG.TABLE_EMBEDDINGS "
            f"(database_name, schema_name, table_name, embedded_text, embedding, model, computed_at) "
            f"SELECT %s, %s, %s, %s, {vector_literal}::VECTOR(FLOAT, 768), %s, %s",
            (table.database_name, table.schema_name, table.table_name, embedded_text, model, _now()),
        )
        conn.commit()
    finally:
        cur.close()


def write_audit_log(conn, action: str, table: TableMetadata, column_name: str | None, detail: str, actor: str) -> None:
    """Append-only -- every real write to Snowflake's own metadata,
    auto-approved or human-approved, gets one row here. Never deleted or
    updated after the fact."""
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO STEWARD_META.CATALOG.AUDIT_LOG "
            "(id, action, database_name, schema_name, table_name, column_name, detail, actor, occurred_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (str(uuid.uuid4()), action, table.database_name, table.schema_name, table.table_name,
             column_name, detail, actor, _now()),
        )
        conn.commit()
    finally:
        cur.close()


def upsert_sql_example(conn, result: SqlExampleResult) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            "DELETE FROM STEWARD_META.CATALOG.SQL_EXAMPLES "
            "WHERE database_name=%s AND schema_name=%s AND table_name=%s",
            (result.database_name, result.schema_name, result.table_name),
        )
        cur.execute(
            "INSERT INTO STEWARD_META.CATALOG.SQL_EXAMPLES "
            "(database_name, schema_name, table_name, sql_text, explanation, validated, validation_error, generated_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (result.database_name, result.schema_name, result.table_name, result.sql_text,
             result.explanation, result.validated, result.validation_error, _now()),
        )
        conn.commit()
    finally:
        cur.close()
