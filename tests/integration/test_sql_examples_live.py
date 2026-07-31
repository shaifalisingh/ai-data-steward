"""Real generate -> EXPLAIN -> execute pipeline against real Snowflake.
Asserts a real validated-pass-rate, not a specific number (LLM output
varies run to run) -- and separately proves the static guard would
actually block a hand-crafted destructive query if one were ever
generated."""
from steward.sql_examples import generate_and_validate_for_tables, static_guard


def test_sql_examples_for_pii_playground_are_mostly_validated(conn, pii_playground_tables):
    results = generate_and_validate_for_tables(conn, pii_playground_tables)
    assert len(results) == len(pii_playground_tables)
    validated_count = sum(1 for r in results if r.validated)
    # Not a hard 100% -- a local model can hallucinate a query that fails
    # even after one corrective retry (seen for real against
    # LIBRARY_CARD_CATALOG.BOOK and SOCIAL_MEDIA_FLOODGATES.TWEET_INGEST
    # in the full run -- see README "What's proven live"). This asserts
    # the mechanism works (most queries validate), not perfection.
    assert validated_count >= len(results) * 0.5


def test_static_guard_blocks_a_hand_crafted_destructive_query():
    assert static_guard("DROP TABLE PII_PLAYGROUND.PUBLIC.CUSTOMER_PROFILE") is not None
    assert static_guard("SELECT 1; DELETE FROM PII_PLAYGROUND.PUBLIC.CUSTOMER_PROFILE") is not None
