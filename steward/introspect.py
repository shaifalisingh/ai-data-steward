"""
INFORMATION_SCHEMA crawl + safe row sampling. Never a bare SELECT * --
builds an explicit column list per table so unsafe/huge types are cast or
skipped rather than blindly fetched: VARIANT/OBJECT/ARRAY get truncated
via SUBSTR(TO_VARCHAR(...)), BINARY/GEOGRAPHY/GEOMETRY are never fetched
at all (a placeholder string stands in), everything else is selected as-is.

All identifiers interpolated into SQL come from Snowflake's own
INFORMATION_SCHEMA output, not user input -- but are still validated
against an allowlist regex before interpolation as defense in depth.
"""
import json
import os
import re

from steward.models import ColumnMetadata, TableMetadata

_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_$]+$")

_TRUNCATED_TYPES = {"VARIANT", "OBJECT", "ARRAY"}
_UNSAMPLED_TYPES = {"BINARY", "GEOGRAPHY", "GEOMETRY"}
SAMPLE_ROW_LIMIT = 5
SAMPLE_TRUNCATE_CHARS = 300


def is_safe_identifier(name: str) -> bool:
    return bool(_IDENTIFIER_RE.match(name))


def _qualified_identifier(*parts: str) -> str:
    for p in parts:
        if not is_safe_identifier(p):
            raise ValueError(f"Unsafe identifier rejected: {p!r}")
    return ".".join(f'"{p}"' for p in parts)


def list_tables(conn, database: str) -> list[TableMetadata]:
    if not is_safe_identifier(database):
        raise ValueError(f"Unsafe database identifier: {database!r}")

    cur = conn.cursor()
    cur.execute(
        f'SELECT table_catalog, table_schema, table_name, table_type, row_count, comment '
        f'FROM "{database}".INFORMATION_SCHEMA.TABLES '
        f"WHERE table_schema != 'INFORMATION_SCHEMA' AND table_type = 'BASE TABLE' "
        f"ORDER BY table_schema, table_name"
    )
    tables = [
        TableMetadata(
            database_name=row[0], schema_name=row[1], table_name=row[2],
            table_type=row[3], row_count=row[4], existing_comment=row[5],
        )
        for row in cur.fetchall()
    ]
    cur.close()
    return tables


def _list_columns(conn, table: TableMetadata) -> list[ColumnMetadata]:
    cur = conn.cursor()
    cur.execute(
        f'SELECT column_name, ordinal_position, data_type, is_nullable, comment '
        f'FROM "{table.database_name}".INFORMATION_SCHEMA.COLUMNS '
        f'WHERE table_schema = %s AND table_name = %s '
        f"ORDER BY ordinal_position",
        (table.schema_name, table.table_name),
    )
    columns = [
        ColumnMetadata(
            column_name=row[0], ordinal_position=row[1], data_type=row[2],
            is_nullable=(row[3] == "YES"), existing_comment=row[4],
        )
        for row in cur.fetchall()
    ]
    cur.close()
    return columns


def _sample_select_expr(col: ColumnMetadata) -> str:
    if not is_safe_identifier(col.column_name):
        raise ValueError(f"Unsafe column identifier: {col.column_name!r}")
    quoted = f'"{col.column_name}"'
    base_type = col.data_type.split("(")[0].upper()
    if base_type in _UNSAMPLED_TYPES:
        return f"'<{base_type} not sampled>' AS {quoted}"
    if base_type in _TRUNCATED_TYPES:
        return f"SUBSTR(TO_VARCHAR({quoted}), 1, {SAMPLE_TRUNCATE_CHARS}) AS {quoted}"
    return quoted


def _sample_rows(conn, table: TableMetadata) -> None:
    """Populates each column's sample_values in place. 0-row tables are
    handled gracefully -- downstream prompts note "no sample rows available"
    rather than erroring."""
    if not table.columns:
        return
    select_list = ", ".join(_sample_select_expr(c) for c in table.columns)
    qualified = _qualified_identifier(table.database_name, table.schema_name, table.table_name)

    cur = conn.cursor()
    try:
        cur.execute(f"SELECT {select_list} FROM {qualified} LIMIT {SAMPLE_ROW_LIMIT}")
        rows = cur.fetchall()
    finally:
        cur.close()

    for col_idx, col in enumerate(table.columns):
        col.sample_values = [row[col_idx] for row in rows]


def crawl_database(conn, database: str) -> list[TableMetadata]:
    tables = list_tables(conn, database)
    for table in tables:
        table.columns = _list_columns(conn, table)
        _sample_rows(conn, table)
    return tables


def crawl(conn, databases: list[str]) -> list[TableMetadata]:
    all_tables = []
    for db in databases:
        all_tables.extend(crawl_database(conn, db))
    return all_tables


def _json_default(obj):
    return str(obj)


def write_snapshot(tables: list[TableMetadata], out_path: str) -> None:
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w") as f:
        json.dump([t.to_dict() for t in tables], f, indent=2, default=_json_default)


def load_snapshot(path: str) -> list[TableMetadata]:
    """Round-trips write_snapshot()'s output back into TableMetadata
    objects -- lets `run_steward.py --stage <name>` resume a later stage
    without re-hitting Snowflake for introspection."""
    with open(path) as f:
        raw = json.load(f)
    tables = []
    for t in raw:
        columns = [ColumnMetadata(**c) for c in t.pop("columns")]
        tables.append(TableMetadata(**t, columns=columns))
    return tables
