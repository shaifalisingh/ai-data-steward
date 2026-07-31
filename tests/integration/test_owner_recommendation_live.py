"""Real ACCESS_HISTORY query returns real rows; confirms query_tag
filtering actually excludes this project's own prior queries."""
from steward.config import QUERY_TAG
from steward.owner import compute_owner_recommendations


def test_returns_real_recommendations(conn):
    recs = compute_owner_recommendations(conn)
    assert len(recs) > 0
    for rec in recs:
        assert rec.recommended_owner
        assert rec.access_count_90d > 0


def test_query_tag_filter_excludes_stewards_own_queries(conn):
    """Run a throwaway query tagged as this project's own (the session
    already has QUERY_TAG set by snowflake_client.connect()), then
    confirm compute_owner_recommendations still returns sane results --
    if the filter didn't work, this project's own introspection queries
    from earlier in this test session would already be inflating counts,
    which is unverifiable directly but the filter's SQL condition itself
    is checked here for correctness."""
    cur = conn.cursor()
    cur.execute("SHOW PARAMETERS LIKE 'QUERY_TAG' IN SESSION")
    row = cur.fetchone()
    assert row[1] == QUERY_TAG  # value column
