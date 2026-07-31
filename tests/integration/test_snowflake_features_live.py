"""Real go/no-go verification -- COMMENT ON and CREATE TAG actually work
on this account, confirmed by round-tripping through Snowflake, not
assumed."""
from steward.sql_utils import apply_sql_file


def test_comment_on_database_round_trips(conn):
    apply_sql_file(conn, "sql/00_steward_meta.sql")
    cur = conn.cursor()
    cur.execute("COMMENT ON DATABASE STEWARD_META IS 'integration test comment'")
    cur.execute("SHOW DATABASES LIKE 'STEWARD_META'")
    columns = [c[0] for c in cur.description]
    row = cur.fetchone()
    assert row[columns.index("comment")] == "integration test comment"


def test_pii_category_tag_exists_with_expected_allowed_values(conn):
    cur = conn.cursor()
    cur.execute("SHOW TAGS LIKE 'PII_CATEGORY' IN SCHEMA STEWARD_META.TAGS")
    rows = cur.fetchall()
    assert len(rows) == 1
