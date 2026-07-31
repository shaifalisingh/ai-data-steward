"""Round-trips a real COMMENT ON and a real tag application through
Snowflake, reads both back live -- proves writeback actually lands, not
just that the SQL didn't error."""
from steward import catalog_writeback as cw


def test_table_comment_round_trips(conn, customer_profile_table):
    cw.write_table_comment(conn, customer_profile_table, "Integration test description.")
    cur = conn.cursor()
    cur.execute(
        "SELECT comment FROM PII_PLAYGROUND.INFORMATION_SCHEMA.TABLES "
        "WHERE table_name = 'CUSTOMER_PROFILE'"
    )
    assert cur.fetchone()[0] == "Integration test description."


def test_column_comment_round_trips(conn, customer_profile_table):
    cw.write_column_comment(conn, customer_profile_table, "FULL_NAME", "Integration test column description.")
    cur = conn.cursor()
    cur.execute(
        "SELECT comment FROM PII_PLAYGROUND.INFORMATION_SCHEMA.COLUMNS "
        "WHERE table_name = 'CUSTOMER_PROFILE' AND column_name = 'FULL_NAME'"
    )
    assert cur.fetchone()[0] == "Integration test column description."


def test_pii_tag_round_trips_via_live_tag_references(conn, customer_profile_table):
    cw.apply_pii_tag(conn, customer_profile_table, "EMAIL_ADDRESS", "EMAIL")
    cur = conn.cursor()
    cur.execute(
        "SELECT tag_value FROM TABLE(PII_PLAYGROUND.INFORMATION_SCHEMA."
        "TAG_REFERENCES_ALL_COLUMNS('\"PII_PLAYGROUND\".\"PUBLIC\".\"CUSTOMER_PROFILE\"', 'table')) "
        "WHERE column_name = 'EMAIL_ADDRESS' AND tag_name = 'PII_CATEGORY'"
    )
    assert cur.fetchone()[0] == "EMAIL"


def test_unset_pii_tag_clears_a_stale_tag(conn, customer_profile_table):
    """Real bug found via the web UI: a column reclassified from PII to
    NOT_PII across runs kept a stale live tag forever, because writeback
    only ever called apply_pii_tag(), never unset. Proven fixed here."""
    cw.apply_pii_tag(conn, customer_profile_table, "CUSTOMER_ID", "EMAIL")
    cw.unset_pii_tag(conn, customer_profile_table, "CUSTOMER_ID")
    cur = conn.cursor()
    cur.execute(
        "SELECT tag_value FROM TABLE(PII_PLAYGROUND.INFORMATION_SCHEMA."
        "TAG_REFERENCES_ALL_COLUMNS('\"PII_PLAYGROUND\".\"PUBLIC\".\"CUSTOMER_PROFILE\"', 'table')) "
        "WHERE column_name = 'CUSTOMER_ID' AND tag_name = 'PII_CATEGORY'"
    )
    assert cur.fetchone() is None


def test_unset_pii_tag_is_a_safe_noop_on_a_never_tagged_column(conn, customer_profile_table):
    cw.unset_pii_tag(conn, customer_profile_table, "ACCOUNT_BALANCE")  # must not raise


def test_tracking_table_upsert_is_idempotent(conn, customer_profile_table):
    cw.upsert_table_metadata(conn, customer_profile_table, "First description", "Domain A", "test-model")
    cw.upsert_table_metadata(conn, customer_profile_table, "Second description", "Domain B", "test-model")
    cur = conn.cursor()
    cur.execute(
        "SELECT business_description FROM STEWARD_META.CATALOG.TABLE_METADATA "
        "WHERE database_name='PII_PLAYGROUND' AND schema_name='PUBLIC' AND table_name='CUSTOMER_PROFILE'"
    )
    rows = cur.fetchall()
    assert len(rows) == 1  # DELETE-then-INSERT, not an accumulating duplicate
    assert rows[0][0] == "Second description"
