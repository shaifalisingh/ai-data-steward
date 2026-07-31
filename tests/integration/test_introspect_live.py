"""Real crawl of the pre-existing (not self-authored) sample databases."""
from steward.introspect import crawl_database


def test_crawls_real_pre_existing_database_returns_tables(conn):
    tables = crawl_database(conn, "LIBRARY_CARD_CATALOG")
    assert len(tables) > 0
    assert all(t.database_name == "LIBRARY_CARD_CATALOG" for t in tables)


def test_variant_columns_are_sampled_and_truncated(conn):
    tables = crawl_database(conn, "LIBRARY_CARD_CATALOG")
    ingest_table = next(t for t in tables if t.table_name == "AUTHOR_INGEST_JSON")
    variant_col = next(c for c in ingest_table.columns if c.data_type == "VARIANT")
    assert len(variant_col.sample_values) > 0
    assert all(len(str(v)) <= 300 for v in variant_col.sample_values)


def test_column_sample_values_reflect_real_data(conn):
    tables = crawl_database(conn, "LIBRARY_CARD_CATALOG")
    author_table = next(t for t in tables if t.table_name == "AUTHOR")
    first_name_col = next(c for c in author_table.columns if c.column_name == "FIRST_NAME")
    assert len(first_name_col.sample_values) > 0
