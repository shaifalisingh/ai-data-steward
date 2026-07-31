"""
AI Readiness Score: a weighted composite of signals the pipeline already
computes for real -- not a new claim, a derived view of existing facts,
same pattern as universal-data-quality-platform's quality_score.py
(1 - quarantined/total).

Four equally-weighted signals, each traceable back to a real pipeline
stage:
  - has_description (25%): did glossary generation succeed for this table?
  - pii_coverage (25%): fraction of this table's columns that got a real
    PII classification (not just attempted -- actually succeeded)
  - has_owner (25%): was a real ACCESS_HISTORY owner recommendation computed?
  - sql_validated (25%): did the generated SQL example actually run
    against real Snowflake (EXPLAIN + execute), not just get generated?

100% "AI Ready" means every one of these is real and present. There's no
fifth, invented signal -- if a future signal doesn't have a real pipeline
stage behind it, it doesn't belong in this score.
"""
from steward import catalog_writeback as cw
from steward.models import GenerationResult, OwnerRecommendation, SqlExampleResult, TableMetadata

WEIGHT_DESCRIPTION = 0.25
WEIGHT_PII_COVERAGE = 0.25
WEIGHT_OWNER = 0.25
WEIGHT_SQL_VALIDATED = 0.25


def compute_table_readiness(
    table: TableMetadata,
    glossary_result: GenerationResult | None,
    pii_result: GenerationResult | None,
    sql_result: SqlExampleResult | None,
    owner_rec: OwnerRecommendation | None,
) -> dict:
    has_description = bool(glossary_result and glossary_result.success)

    pii_coverage = 0.0
    if pii_result and pii_result.success and table.columns:
        classified = {c["column_name"] for c in pii_result.data.get("classifications", [])}
        real_columns = {c.column_name for c in table.columns}
        pii_coverage = len(classified & real_columns) / len(real_columns)

    has_owner = owner_rec is not None
    sql_validated = bool(sql_result and sql_result.validated)

    score = round(
        100 * (
            WEIGHT_DESCRIPTION * has_description
            + WEIGHT_PII_COVERAGE * pii_coverage
            + WEIGHT_OWNER * has_owner
            + WEIGHT_SQL_VALIDATED * sql_validated
        ),
        1,
    )

    return {
        "has_description": has_description,
        "pii_coverage": round(pii_coverage, 4),
        "has_owner": has_owner,
        "sql_validated": sql_validated,
        "readiness_score": score,
    }


def compute_and_store_readiness_scores(
    tables: list[TableMetadata],
    glossary_results: dict,
    pii_results: dict,
    sql_results: list[SqlExampleResult],
    owner_recs: list[OwnerRecommendation],
) -> dict:
    from steward.snowflake_client import connect

    sql_by_table = {(r.database_name, r.schema_name, r.table_name): r for r in sql_results}
    owner_by_table = {(r.database_name, r.schema_name, r.table_name): r for r in owner_recs}

    conn = connect()
    scores = {}
    try:
        for table in tables:
            key = (table.database_name, table.schema_name, table.table_name)
            readiness = compute_table_readiness(
                table,
                glossary_results.get(table.qualified_name),
                pii_results.get(table.qualified_name),
                sql_by_table.get(key),
                owner_by_table.get(key),
            )
            cw.upsert_readiness_score(conn, table, readiness)
            scores[table.qualified_name] = readiness["readiness_score"]
    finally:
        conn.close()
    return scores
