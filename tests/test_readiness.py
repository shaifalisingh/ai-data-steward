"""Pure: compute_table_readiness is a pure function over its inputs, no
live dependency needed."""
from steward.models import (
    ColumnMetadata,
    GenerationResult,
    OwnerRecommendation,
    SqlExampleResult,
    TableMetadata,
)
from steward.readiness import compute_table_readiness


def _table(n_columns=2):
    return TableMetadata(
        database_name="DB", schema_name="SCHEMA", table_name="T",
        table_type="BASE TABLE", row_count=10, existing_comment=None,
        columns=[ColumnMetadata(column_name=f"COL{i}", data_type="TEXT", ordinal_position=i, is_nullable=True) for i in range(n_columns)],
    )


def test_all_signals_present_scores_100():
    table = _table(n_columns=2)
    glossary = GenerationResult(success=True, data={"business_description": "x"})
    pii = GenerationResult(success=True, data={"classifications": [{"column_name": "COL0"}, {"column_name": "COL1"}]})
    sql = SqlExampleResult(database_name="DB", schema_name="SCHEMA", table_name="T", sql_text="SELECT 1", explanation="x", validated=True)
    owner = OwnerRecommendation(database_name="DB", schema_name="SCHEMA", table_name="T", recommended_owner="alice", access_count_90d=5, distinct_queries_90d=2, total_distinct_users_90d=1, caveat="")

    readiness = compute_table_readiness(table, glossary, pii, sql, owner)
    assert readiness["readiness_score"] == 100.0
    assert readiness["has_description"] is True
    assert readiness["pii_coverage"] == 1.0
    assert readiness["has_owner"] is True
    assert readiness["sql_validated"] is True


def test_no_signals_present_scores_0():
    table = _table()
    readiness = compute_table_readiness(table, None, None, None, None)
    assert readiness["readiness_score"] == 0.0


def test_partial_pii_coverage_is_a_fraction_not_boolean():
    table = _table(n_columns=4)
    pii = GenerationResult(success=True, data={"classifications": [{"column_name": "COL0"}, {"column_name": "COL1"}]})
    readiness = compute_table_readiness(table, None, pii, None, None)
    assert readiness["pii_coverage"] == 0.5


def test_failed_generation_result_does_not_count_as_present():
    table = _table()
    glossary = GenerationResult(success=False, error="boom")
    readiness = compute_table_readiness(table, glossary, None, None, None)
    assert readiness["has_description"] is False


def test_unvalidated_sql_does_not_count():
    table = _table()
    sql = SqlExampleResult(database_name="DB", schema_name="SCHEMA", table_name="T", sql_text="bad", explanation="x", validated=False, validation_error="nope")
    readiness = compute_table_readiness(table, None, None, sql, None)
    assert readiness["sql_validated"] is False


def test_score_is_weighted_average_of_four_equal_signals():
    """Exactly one of four signals present -> 25%."""
    table = _table()
    owner = OwnerRecommendation(database_name="DB", schema_name="SCHEMA", table_name="T", recommended_owner="alice", access_count_90d=1, distinct_queries_90d=1, total_distinct_users_90d=1, caveat="")
    readiness = compute_table_readiness(table, None, None, None, owner)
    assert readiness["readiness_score"] == 25.0
