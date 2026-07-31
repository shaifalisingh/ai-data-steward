"""
Real bug found applying sql/*.sql for the first time: naively checking
whether a semicolon-split chunk "starts with --" silently dropped the
first real statement in every file, because each file opens with a
multi-line comment block immediately followed by the first DDL statement
in the same chunk (no semicolon between them) -- the combined chunk
starts with "--" even though it also contains real SQL, so it got
skipped entirely. `CREATE DATABASE IF NOT EXISTS STEWARD_META` never ran;
the very next statement failed with "Database 'STEWARD_META' does not
exist." Fixed by stripping full-line comments first, then splitting on
semicolons -- never checking "does the whole chunk start with --".
"""


def split_sql_statements(sql_text: str) -> list[str]:
    lines = [line for line in sql_text.splitlines() if not line.strip().startswith("--")]
    cleaned = "\n".join(lines)
    return [stmt.strip() for stmt in cleaned.split(";") if stmt.strip()]


def apply_sql_file(conn, path: str) -> list[str]:
    """Executes every statement in a .sql file, returns the first line of
    each statement executed (for progress printing)."""
    with open(path) as f:
        sql_text = f.read()
    executed = []
    cur = conn.cursor()
    try:
        for stmt in split_sql_statements(sql_text):
            cur.execute(stmt)
            executed.append(stmt.splitlines()[0][:80])
    finally:
        cur.close()
    return executed
