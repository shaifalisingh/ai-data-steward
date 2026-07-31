"""Pure: identifier allowlist regex. Defense-in-depth -- these values
come from Snowflake's own INFORMATION_SCHEMA, not user input, but are
still validated before string-interpolation into SQL."""
import pytest

from steward.introspect import is_safe_identifier


@pytest.mark.parametrize("identifier", ["CUSTOMERS", "customer_profile", "T1", "COL$1", "a", "A_B_C_123"])
def test_accepts_normal_identifiers(identifier):
    assert is_safe_identifier(identifier) is True


@pytest.mark.parametrize("identifier", [
    "CUSTOMERS; DROP TABLE X",
    "CUSTOMERS--comment",
    'CUSTOMERS"',
    "CUSTOMERS'",
    "CUSTOMERS OR 1=1",
    "",
    "col name",
    "col.name",
])
def test_rejects_unsafe_identifiers(identifier):
    assert is_safe_identifier(identifier) is False
