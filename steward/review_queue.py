"""
The Review Queue: a PII classification below REVIEW_CONFIDENCE_THRESHOLD
doesn't get written straight to Snowflake's COMMENT/TAG metadata. It sits
here as PENDING until a human approves or rejects it. Every actual write
to Snowflake -- auto-approved (confidence high enough) or human-approved
(via this queue) -- gets logged to AUDIT_LOG, so there's always a real
answer to "why does this column have this tag."

This directly answers the gap in the original design: writeback happened
unconditionally, with no human in the loop before AI-generated
classifications hit production metadata.
"""
import uuid
from datetime import datetime, timezone

from steward import catalog_writeback as cw
from steward.models import TableMetadata


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _existing_pending_id(conn, table: TableMetadata, column_name: str) -> str | None:
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT id FROM STEWARD_META.CATALOG.REVIEW_QUEUE "
            "WHERE database_name=%s AND schema_name=%s AND table_name=%s AND column_name=%s AND status='PENDING'",
            (table.database_name, table.schema_name, table.table_name, column_name),
        )
        row = cur.fetchone()
        return row[0] if row else None
    finally:
        cur.close()


def enqueue_for_review(conn, table: TableMetadata, column_name: str, category: str, confidence: float, reasoning: str) -> str:
    """Idempotent per (table, column): if a PENDING item already exists
    for this exact column, it's left alone (not duplicated) -- a human
    hasn't acted on it yet, re-running the pipeline shouldn't spam the
    queue with copies of the same open question."""
    existing_id = _existing_pending_id(conn, table, column_name)
    if existing_id:
        return existing_id

    item_id = str(uuid.uuid4())
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO STEWARD_META.CATALOG.REVIEW_QUEUE "
            "(id, database_name, schema_name, table_name, column_name, proposed_category, confidence, reasoning, status, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'PENDING', %s)",
            (item_id, table.database_name, table.schema_name, table.table_name, column_name, category, confidence, reasoning, _now()),
        )
        conn.commit()
    finally:
        cur.close()
    return item_id


def list_pending(conn) -> list[dict]:
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT id, database_name, schema_name, table_name, column_name, proposed_category, confidence, reasoning, created_at "
            "FROM STEWARD_META.CATALOG.REVIEW_QUEUE WHERE status='PENDING' ORDER BY created_at"
        )
        rows = cur.fetchall()
    finally:
        cur.close()
    return [
        {"id": r[0], "database": r[1], "schema": r[2], "table": r[3], "column": r[4],
         "proposed_category": r[5], "confidence": r[6], "reasoning": r[7], "created_at": r[8]}
        for r in rows
    ]


def _get_item(conn, item_id: str) -> dict | None:
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT database_name, schema_name, table_name, column_name, proposed_category "
            "FROM STEWARD_META.CATALOG.REVIEW_QUEUE WHERE id=%s AND status='PENDING'",
            (item_id,),
        )
        row = cur.fetchone()
    finally:
        cur.close()
    if not row:
        return None
    return {"database": row[0], "schema": row[1], "table": row[2], "column": row[3], "category": row[4]}


def approve_item(conn, item_id: str, reviewer: str) -> bool:
    """Applies the real COMMENT/TAG the queued item proposed, marks the
    queue row APPROVED, and logs the write to AUDIT_LOG with a human
    actor. Returns False if the item doesn't exist or was already
    resolved."""
    item = _get_item(conn, item_id)
    if not item:
        return False

    table = TableMetadata(
        database_name=item["database"], schema_name=item["schema"], table_name=item["table"],
        table_type="BASE TABLE", row_count=None, existing_comment=None,
    )
    cw.apply_pii_tag(conn, table, item["column"], item["category"])
    cw.write_audit_log(
        conn, "PII_TAG_APPLIED", table, item["column"],
        f"Approved from review queue: {item['category']}", f"human:{reviewer}",
    )

    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE STEWARD_META.CATALOG.REVIEW_QUEUE SET status='APPROVED', reviewed_by=%s, reviewed_at=%s WHERE id=%s",
            (reviewer, _now(), item_id),
        )
        conn.commit()
    finally:
        cur.close()
    return True


def reject_item(conn, item_id: str, reviewer: str) -> bool:
    """Marks the item REJECTED -- no tag is ever applied for a rejected
    classification. Logged to AUDIT_LOG for the same reason approvals are:
    a real record of who decided what."""
    item = _get_item(conn, item_id)
    if not item:
        return False

    table = TableMetadata(
        database_name=item["database"], schema_name=item["schema"], table_name=item["table"],
        table_type="BASE TABLE", row_count=None, existing_comment=None,
    )
    cw.write_audit_log(
        conn, "REVIEW_REJECTED", table, item["column"],
        f"Rejected proposed category: {item['category']}", f"human:{reviewer}",
    )

    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE STEWARD_META.CATALOG.REVIEW_QUEUE SET status='REJECTED', reviewed_by=%s, reviewed_at=%s WHERE id=%s",
            (reviewer, _now(), item_id),
        )
        conn.commit()
    finally:
        cur.close()
    return True
