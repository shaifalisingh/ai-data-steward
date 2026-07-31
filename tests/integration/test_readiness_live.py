"""Real readiness computation + storage against real Snowflake."""
from steward import catalog_writeback as cw
from steward.readiness import compute_table_readiness


def test_readiness_score_round_trips(conn, customer_profile_table):
    readiness = compute_table_readiness(customer_profile_table, None, None, None, None)
    cw.upsert_readiness_score(conn, customer_profile_table, readiness)

    cur = conn.cursor()
    cur.execute(
        "SELECT readiness_score FROM STEWARD_META.CATALOG.READINESS_SCORES "
        "WHERE database_name='PII_PLAYGROUND' AND schema_name='PUBLIC' AND table_name='CUSTOMER_PROFILE'"
    )
    assert cur.fetchone()[0] == readiness["readiness_score"]
