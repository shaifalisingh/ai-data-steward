"""
Real Snowflake + real Ollama, no mocks. Not run in CI (see .github/workflows/ci.yml
and README "Known limitations" for why) -- run locally with:
  pytest tests/integration/ -v -m integration
"""
import pytest

from steward.introspect import crawl_database
from steward.snowflake_client import connect


def pytest_configure(config):
    config.addinivalue_line("markers", "integration: real Snowflake + real Ollama, not run in CI")


def pytest_collection_modifyitems(items):
    for item in items:
        item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def conn():
    connection = connect()
    yield connection
    connection.close()


@pytest.fixture(scope="session")
def pii_playground_tables(conn):
    return crawl_database(conn, "PII_PLAYGROUND")


@pytest.fixture(scope="session")
def customer_profile_table(pii_playground_tables):
    return next(t for t in pii_playground_tables if t.table_name == "CUSTOMER_PROFILE")
