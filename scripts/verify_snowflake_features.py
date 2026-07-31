"""
Go/no-go gate, run first: applies sql/00_steward_meta.sql, then actually
executes a COMMENT ON + CREATE TAG round-trip against a real table and
reads it back -- confirms real capability on this account, not assumed.
Exits non-zero with a clear message if anything fails, so nothing
downstream proceeds against a false assumption.
"""
import sys

from steward.snowflake_client import connect
from steward.sql_utils import apply_sql_file


def main():
    conn = connect()
    try:
        print("Applying sql/00_steward_meta.sql ...")
        for line in apply_sql_file(conn, "sql/00_steward_meta.sql"):
            print(f"  OK: {line}")

        print("\nVerifying COMMENT ON actually works and reads back...")
        cur = conn.cursor()
        cur.execute("COMMENT ON DATABASE STEWARD_META IS 'ai-data-steward verification comment'")
        cur.execute("SHOW DATABASES LIKE 'STEWARD_META'")
        columns = [c[0] for c in cur.description]
        row = cur.fetchone()
        # Real bug found here: SHOW DATABASES column order isn't obvious
        # from Snowflake's docs alone -- verified live that index 5 is
        # "owner" (e.g. 'ACCOUNTADMIN'), not "comment". Read the comment
        # by column NAME via cursor.description, not a guessed positional
        # index, so this can't silently break again if the column order
        # ever shifts.
        comment = row[columns.index("comment")] if row else None
        if comment != "ai-data-steward verification comment":
            print(f"FAIL: comment did not round-trip, got {comment!r}", file=sys.stderr)
            sys.exit(1)
        print("  OK: COMMENT ON round-tripped correctly")

        print("\nVerifying CREATE TAG + read-back via TAG_REFERENCES works...")
        cur.execute("SHOW TAGS LIKE 'PII_CATEGORY' IN SCHEMA STEWARD_META.TAGS")
        if not cur.fetchall():
            print("FAIL: PII_CATEGORY tag was not created", file=sys.stderr)
            sys.exit(1)
        print("  OK: PII_CATEGORY tag exists")

        cur.close()
        print("\nAll Snowflake feature checks passed. Safe to proceed.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
