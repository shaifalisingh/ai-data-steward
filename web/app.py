"""
Real Jinja templates, one file (matches mock_alerts_server.py's simplicity
level, but this is a real UI, not a mock). Every route queries Snowflake
live at request time -- no export/cache step. The table-detail page's PII
tags come from a live TAG_REFERENCES_ALL_COLUMNS call against Snowflake's
own tag system, not a copy sitting in STEWARD_META -- proving "live, not
stale export" concretely, not just claiming it.
"""
from flask import Flask, abort, render_template, request

from steward.introspect import is_safe_identifier
from steward.snowflake_client import connect

app = Flask(__name__)


def _validate_identifiers(*parts: str) -> None:
    for p in parts:
        if not is_safe_identifier(p):
            abort(400, description=f"Unsafe identifier: {p!r}")


@app.get("/healthz")
def healthz():
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT 1")
        cur.fetchone()
    finally:
        conn.close()
    return {"status": "ok"}


@app.get("/")
def search():
    query = request.args.get("q", "").strip()
    conn = connect()
    try:
        cur = conn.cursor()
        if query:
            cur.execute(
                "SELECT database_name, schema_name, table_name, business_description, likely_domain "
                "FROM STEWARD_META.CATALOG.TABLE_METADATA "
                "WHERE table_name ILIKE %s OR business_description ILIKE %s "
                "ORDER BY database_name, schema_name, table_name",
                (f"%{query}%", f"%{query}%"),
            )
        else:
            cur.execute(
                "SELECT database_name, schema_name, table_name, business_description, likely_domain "
                "FROM STEWARD_META.CATALOG.TABLE_METADATA "
                "ORDER BY database_name, schema_name, table_name"
            )
        rows = cur.fetchall()
    finally:
        conn.close()

    tables = [
        {"database": r[0], "schema": r[1], "table": r[2], "description": r[3], "domain": r[4]}
        for r in rows
    ]
    return render_template("search.html", tables=tables, query=query)


@app.get("/table/<database>/<schema>/<table>")
def table_detail(database, schema, table):
    _validate_identifiers(database, schema, table)
    conn = connect()
    try:
        cur = conn.cursor()

        cur.execute(
            "SELECT business_description, likely_domain, generated_at, generation_model "
            "FROM STEWARD_META.CATALOG.TABLE_METADATA "
            "WHERE database_name=%s AND schema_name=%s AND table_name=%s",
            (database, schema, table),
        )
        table_row = cur.fetchone()
        if table_row is None:
            abort(404, description="No catalog entry for this table -- has run_steward.py been run?")

        cur.execute(
            "SELECT column_name, description, pii_category, pii_confidence, pii_reasoning "
            "FROM STEWARD_META.CATALOG.COLUMN_METADATA "
            "WHERE database_name=%s AND schema_name=%s AND table_name=%s ORDER BY column_name",
            (database, schema, table),
        )
        columns = [
            {"name": r[0], "description": r[1], "pii_category": r[2], "pii_confidence": r[3], "pii_reasoning": r[4]}
            for r in cur.fetchall()
        ]

        cur.execute(
            "SELECT sql_text, explanation, validated, validation_error "
            "FROM STEWARD_META.CATALOG.SQL_EXAMPLES "
            "WHERE database_name=%s AND schema_name=%s AND table_name=%s",
            (database, schema, table),
        )
        sql_row = cur.fetchone()
        sql_example = (
            {"sql": sql_row[0], "explanation": sql_row[1], "validated": sql_row[2], "error": sql_row[3]}
            if sql_row else None
        )

        cur.execute(
            "SELECT recommended_owner, access_count_90d, total_distinct_users_90d, caveat "
            "FROM STEWARD_META.CATALOG.OWNER_RECOMMENDATIONS "
            "WHERE database_name=%s AND schema_name=%s AND table_name=%s",
            (database, schema, table),
        )
        owner_row = cur.fetchone()
        owner = (
            {"name": owner_row[0], "access_count": owner_row[1], "distinct_users": owner_row[2], "caveat": owner_row[3]}
            if owner_row else None
        )

        # Live, straight from Snowflake's own tag system -- not a copy of
        # what's in COLUMN_METADATA, proving the "live, not stale" claim.
        cur.execute(
            f'SELECT column_name, tag_value FROM TABLE("{database}".INFORMATION_SCHEMA.'
            f"TAG_REFERENCES_ALL_COLUMNS('\"{database}\".\"{schema}\".\"{table}\"', 'table')) "
            f"WHERE tag_name = 'PII_CATEGORY'"
        )
        live_tags = {r[0]: r[1] for r in cur.fetchall()}
    finally:
        conn.close()

    return render_template(
        "table_detail.html",
        database=database, schema=schema, table=table,
        description=table_row[0], domain=table_row[1],
        generated_at=table_row[2], model=table_row[3],
        columns=columns, sql_example=sql_example, owner=owner, live_tags=live_tags,
    )


@app.get("/pii")
def pii_inventory():
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT database_name, schema_name, table_name, column_name, pii_category, pii_confidence, pii_reasoning "
            "FROM STEWARD_META.CATALOG.COLUMN_METADATA "
            "WHERE pii_category != 'NOT_PII' "
            "ORDER BY database_name, schema_name, table_name, column_name"
        )
        rows = cur.fetchall()
    finally:
        conn.close()

    findings = [
        {"database": r[0], "schema": r[1], "table": r[2], "column": r[3],
         "category": r[4], "confidence": r[5], "reasoning": r[6]}
        for r in rows
    ]
    return render_template("pii_inventory.html", findings=findings)


if __name__ == "__main__":
    app.run(debug=True, port=5050)
