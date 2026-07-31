"""
Applies sql/02_masking.sql (tag-based masking policy + a demo-only
lower-privileged role) and demonstrates it live: the same SELECT, run as
ACCOUNTADMIN vs STEWARD_DEMO_ANALYST, proving the masking policy actually
changes what's returned -- not just that the DDL didn't error.

STEWARD_DEMO_ANALYST is scoped to PII_PLAYGROUND only, granted to this
account's one real user purely so the role switch is possible to
demonstrate -- see sql/02_masking.sql for the exact grants.
"""
from steward.sql_utils import apply_sql_file


def apply_masking_policy(conn) -> list[str]:
    return apply_sql_file(conn, "sql/02_masking.sql")


def demonstrate_masking(conn, database: str, schema: str, table: str, columns: list[str], limit: int = 3) -> dict:
    col_list = ", ".join(f'"{c}"' for c in columns)
    query = f'SELECT {col_list} FROM "{database}"."{schema}"."{table}" LIMIT {limit}'

    cur = conn.cursor()
    cur.execute("SELECT CURRENT_ROLE()")
    original_role = cur.fetchone()[0]

    cur.execute(query)
    admin_rows = cur.fetchall()

    cur.execute("USE ROLE STEWARD_DEMO_ANALYST")
    cur.execute(query)
    analyst_rows = cur.fetchall()

    cur.execute(f"USE ROLE {original_role}")
    cur.close()

    return {"columns": columns, "as_accountadmin": admin_rows, "as_steward_demo_analyst": analyst_rows}
