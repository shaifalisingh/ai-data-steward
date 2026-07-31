"""Real enqueue -> approve/reject round-trip against real Snowflake,
proving the approved tag actually lands and the rejected one never does."""
import uuid

from steward import review_queue
from steward.catalog_writeback import unset_pii_tag


def _fresh_test_column() -> str:
    """A unique fake column name per test run, so tests don't collide
    with each other's queue state."""
    return f"TEST_COL_{uuid.uuid4().hex[:8]}"


def test_enqueue_is_idempotent_for_the_same_pending_item(conn, customer_profile_table):
    column = _fresh_test_column()
    id1 = review_queue.enqueue_for_review(conn, customer_profile_table, column, "EMAIL", 0.5, "test reasoning")
    id2 = review_queue.enqueue_for_review(conn, customer_profile_table, column, "EMAIL", 0.5, "test reasoning")
    assert id1 == id2  # second call finds the existing PENDING row, doesn't duplicate


def test_approve_applies_the_real_tag(conn, customer_profile_table):
    # approve_item() calls ALTER TABLE ... MODIFY COLUMN, which needs a
    # column that actually exists -- unlike enqueue/reject (plain
    # INSERT/UPDATE on REVIEW_QUEUE), a fake column name fails here for
    # real, so this test uses a genuine column and cleans up after itself.
    column = "ACCOUNT_BALANCE"
    item_id = review_queue.enqueue_for_review(conn, customer_profile_table, column, "EMAIL", 0.5, "test reasoning")

    ok = review_queue.approve_item(conn, item_id, "test_reviewer")
    assert ok is True

    cur = conn.cursor()
    cur.execute(
        "SELECT tag_value FROM TABLE(PII_PLAYGROUND.INFORMATION_SCHEMA.TAG_REFERENCES_ALL_COLUMNS("
        "'\"PII_PLAYGROUND\".\"PUBLIC\".\"CUSTOMER_PROFILE\"', 'table')) "
        f"WHERE column_name = '{column}' AND tag_name = 'PII_CATEGORY'"
    )
    assert cur.fetchone()[0] == "EMAIL"
    unset_pii_tag(conn, customer_profile_table, column)  # restore -- ACCOUNT_BALANCE isn't really PII


def test_reject_never_applies_a_tag(conn, customer_profile_table):
    column = _fresh_test_column()
    item_id = review_queue.enqueue_for_review(conn, customer_profile_table, column, "EMAIL", 0.5, "test reasoning")

    ok = review_queue.reject_item(conn, item_id, "test_reviewer")
    assert ok is True

    cur = conn.cursor()
    cur.execute(
        "SELECT tag_value FROM TABLE(PII_PLAYGROUND.INFORMATION_SCHEMA.TAG_REFERENCES_ALL_COLUMNS("
        "'\"PII_PLAYGROUND\".\"PUBLIC\".\"CUSTOMER_PROFILE\"', 'table')) "
        f"WHERE column_name = '{column}' AND tag_name = 'PII_CATEGORY'"
    )
    assert cur.fetchone() is None


def test_approve_on_already_resolved_item_returns_false(conn, customer_profile_table):
    column = "ACCOUNT_BALANCE"
    item_id = review_queue.enqueue_for_review(conn, customer_profile_table, column, "EMAIL", 0.5, "test reasoning")
    review_queue.approve_item(conn, item_id, "test_reviewer")

    assert review_queue.approve_item(conn, item_id, "second_reviewer") is False
    unset_pii_tag(conn, customer_profile_table, column)  # restore -- ACCOUNT_BALANCE isn't really PII
