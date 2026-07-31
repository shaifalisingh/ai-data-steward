"""
Real Jinja templates, one file (matches mock_alerts_server.py's simplicity
level, but this is a real UI, not a mock). Every route queries Snowflake
live at request time -- no export/cache step. The table-detail page's PII
tags come from a live TAG_REFERENCES_ALL_COLUMNS call against Snowflake's
own tag system, not a copy sitting in STEWARD_META -- proving "live, not
stale export" concretely, not just claiming it.
"""
from flask import Flask, abort, redirect, render_template, request, url_for

from steward import review_queue
from steward.embeddings import semantic_search
from steward.introspect import is_safe_identifier
from steward.masking import demonstrate_masking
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
        base = (
            "SELECT m.database_name, m.schema_name, m.table_name, m.business_description, m.likely_domain, r.readiness_score "
            "FROM STEWARD_META.CATALOG.TABLE_METADATA m "
            "LEFT JOIN STEWARD_META.CATALOG.READINESS_SCORES r "
            "  ON m.database_name=r.database_name AND m.schema_name=r.schema_name AND m.table_name=r.table_name "
        )
        if query:
            cur.execute(
                base + "WHERE m.table_name ILIKE %s OR m.business_description ILIKE %s "
                "ORDER BY m.database_name, m.schema_name, m.table_name",
                (f"%{query}%", f"%{query}%"),
            )
        else:
            cur.execute(base + "ORDER BY m.database_name, m.schema_name, m.table_name")
        rows = cur.fetchall()
    finally:
        conn.close()

    tables = [
        {"database": r[0], "schema": r[1], "table": r[2], "description": r[3], "domain": r[4], "readiness": r[5]}
        for r in rows
    ]
    return render_template("search.html", tables=tables, query=query)


@app.get("/semantic")
def semantic_search_page():
    query = request.args.get("q", "").strip()
    results = []
    if query:
        conn = connect()
        try:
            results = semantic_search(conn, query, limit=10)
        finally:
            conn.close()
    return render_template("semantic_search.html", query=query, results=results)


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

        cur.execute(
            "SELECT readiness_score, has_description, pii_coverage, has_owner, sql_validated "
            "FROM STEWARD_META.CATALOG.READINESS_SCORES "
            "WHERE database_name=%s AND schema_name=%s AND table_name=%s",
            (database, schema, table),
        )
        readiness_row = cur.fetchone()
        readiness = (
            {"score": readiness_row[0], "has_description": readiness_row[1], "pii_coverage": readiness_row[2],
             "has_owner": readiness_row[3], "sql_validated": readiness_row[4]}
            if readiness_row else None
        )

        all_pending = review_queue.list_pending(conn)
        pending = [p for p in all_pending if p["database"] == database and p["schema"] == schema and p["table"] == table]
    finally:
        conn.close()

    return render_template(
        "table_detail.html",
        database=database, schema=schema, table=table,
        description=table_row[0], domain=table_row[1],
        generated_at=table_row[2], model=table_row[3],
        columns=columns, sql_example=sql_example, owner=owner, live_tags=live_tags,
        readiness=readiness, pending=pending,
    )


@app.get("/review")
def review_list():
    conn = connect()
    try:
        pending = review_queue.list_pending(conn)
    finally:
        conn.close()
    return render_template("review_queue.html", pending=pending)


@app.post("/review/<item_id>/approve")
def review_approve(item_id):
    reviewer = request.form.get("reviewer", "web_ui_reviewer").strip() or "web_ui_reviewer"
    conn = connect()
    try:
        ok = review_queue.approve_item(conn, item_id, reviewer)
    finally:
        conn.close()
    if not ok:
        abort(404, description="Review item not found or already resolved")
    return redirect(url_for("review_list"))


@app.post("/review/<item_id>/reject")
def review_reject(item_id):
    reviewer = request.form.get("reviewer", "web_ui_reviewer").strip() or "web_ui_reviewer"
    conn = connect()
    try:
        ok = review_queue.reject_item(conn, item_id, reviewer)
    finally:
        conn.close()
    if not ok:
        abort(404, description="Review item not found or already resolved")
    return redirect(url_for("review_list"))


@app.get("/audit")
def audit_log():
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT action, database_name, schema_name, table_name, column_name, detail, actor, occurred_at "
            "FROM STEWARD_META.CATALOG.AUDIT_LOG ORDER BY occurred_at DESC LIMIT 200"
        )
        rows = cur.fetchall()
    finally:
        conn.close()
    entries = [
        {"action": r[0], "database": r[1], "schema": r[2], "table": r[3], "column": r[4],
         "detail": r[5], "actor": r[6], "occurred_at": r[7]}
        for r in rows
    ]
    return render_template("audit_log.html", entries=entries)


@app.get("/masking")
def masking_demo():
    conn = connect()
    try:
        result = demonstrate_masking(
            conn, "PII_PLAYGROUND", "PUBLIC", "CUSTOMER_PROFILE",
            ["FULL_NAME", "EMAIL_ADDRESS", "PHONE_NUMBER", "ACCOUNT_BALANCE"],
        )
    finally:
        conn.close()
    return render_template("masking_demo.html", result=result)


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
