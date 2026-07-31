"""
Generate an example SQL query per table, then actually prove it runs
against real Snowflake -- never just trust the LLM. Two layers:
1. A static guard (pure, unit-tested) rejecting anything that isn't a
   SELECT/WITH or that contains a destructive keyword -- real
   defense-in-depth given this trial account only has ACCOUNTADMIN
   available (no scoped read-only role to fall back on), so this
   string-level guard is what's actually protecting against a
   hallucinated destructive query here, not the role.
2. Real validation: EXPLAIN USING TEXT (cheap, catches hallucinated
   table/column names and syntax errors at compile time), then execute
   with LIMIT 1 appended if the query doesn't already have one.

On failure: one corrective retry, feeding the exact Snowflake error and
the table's real column names back into a new prompt. Still failing ->
record validated=False with the error, never write a fabricated success.
"""
import re

from steward import ollama_client
from steward.models import SqlExampleResult, TableMetadata
from steward.prompts import sql_example_prompt
from steward.schemas import SQL_EXAMPLE_SCHEMA

_FORBIDDEN_KEYWORDS_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|MERGE|COPY|GRANT|TRUNCATE)\b", re.IGNORECASE
)
_ALLOWED_START_RE = re.compile(r"^\s*(SELECT|WITH)\b", re.IGNORECASE)
_HAS_LIMIT_RE = re.compile(r"\bLIMIT\s+\d+\b", re.IGNORECASE)


def static_guard(sql: str) -> str | None:
    """Returns an error string if the SQL fails the guard, else None."""
    if not _ALLOWED_START_RE.match(sql or ""):
        return "Query must start with SELECT or WITH"
    if _FORBIDDEN_KEYWORDS_RE.search(sql):
        return "Query contains a forbidden keyword (INSERT/UPDATE/DELETE/DROP/ALTER/CREATE/MERGE/COPY/GRANT/TRUNCATE)"
    return None


def _ensure_limit(sql: str) -> str:
    if _HAS_LIMIT_RE.search(sql):
        return sql
    return sql.rstrip().rstrip(";") + " LIMIT 1"


def _validate_against_snowflake(conn, sql: str) -> str | None:
    cur = conn.cursor()
    try:
        cur.execute(f"EXPLAIN USING TEXT {sql}")
    except Exception as e:
        return f"EXPLAIN failed: {e}"
    finally:
        cur.close()

    cur = conn.cursor()
    try:
        cur.execute(_ensure_limit(sql))
        cur.fetchall()
    except Exception as e:
        return f"Execution failed: {e}"
    finally:
        cur.close()
    return None


def _result(table: TableMetadata, sql, explanation, validated, error=None) -> SqlExampleResult:
    return SqlExampleResult(
        database_name=table.database_name, schema_name=table.schema_name, table_name=table.table_name,
        sql_text=sql, explanation=explanation, validated=validated, validation_error=error,
    )


def generate_and_validate_sql_example(conn, table: TableMetadata) -> SqlExampleResult:
    real_columns = [c.column_name for c in table.columns]

    gen = ollama_client.generate(sql_example_prompt(table), SQL_EXAMPLE_SCHEMA)
    if not gen.success:
        return _result(table, None, None, False, f"LLM generation failed: {gen.error}")

    sql, explanation = gen.data["sql"], gen.data.get("explanation")
    error = static_guard(sql) or _validate_against_snowflake(conn, sql)
    if not error:
        return _result(table, sql, explanation, True)

    # One corrective retry, real Snowflake error + real column names fed back.
    retry_prompt = sql_example_prompt(table, prior_error=error, real_columns=real_columns)
    gen2 = ollama_client.generate(retry_prompt, SQL_EXAMPLE_SCHEMA)
    if not gen2.success:
        return _result(table, sql, explanation, False, error)

    sql2, explanation2 = gen2.data["sql"], gen2.data.get("explanation")
    error2 = static_guard(sql2) or _validate_against_snowflake(conn, sql2)
    return _result(table, sql2, explanation2, error2 is None, error2)


def generate_and_validate_for_tables(conn, tables: list[TableMetadata]) -> list[SqlExampleResult]:
    """Isolated per-table -- one bad table's exception never aborts the run."""
    results = []
    for table in tables:
        try:
            results.append(generate_and_validate_sql_example(conn, table))
        except Exception as e:
            results.append(_result(table, None, None, False, f"Unhandled error: {e}"))
    return results
