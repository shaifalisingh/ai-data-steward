"""Pure: static DDL/DML rejection, LIMIT detection/injection -- all pure
string/regex logic. This guard is the real defense-in-depth against a
hallucinated destructive query, given the trial account only has
ACCOUNTADMIN available (no scoped read-only role to fall back on)."""
from steward.sql_examples import _ensure_limit, static_guard


def test_allows_plain_select():
    assert static_guard("SELECT * FROM t") is None


def test_allows_with_cte():
    assert static_guard("WITH cte AS (SELECT 1) SELECT * FROM cte") is None


def test_rejects_statement_not_starting_with_select_or_with():
    assert static_guard("EXPLAIN SELECT * FROM t") is not None


def test_rejects_insert():
    assert static_guard("SELECT 1; INSERT INTO t VALUES (1)") is not None


def test_rejects_delete():
    assert static_guard("SELECT * FROM t WHERE id IN (SELECT id FROM t2); DELETE FROM t") is not None


def test_rejects_drop():
    assert static_guard("DROP TABLE t") is not None


def test_rejects_truncate():
    assert static_guard("SELECT 1; TRUNCATE TABLE t") is not None


def test_rejects_grant():
    assert static_guard("SELECT 1; GRANT ALL ON t TO PUBLIC") is not None


def test_case_insensitive_keyword_matching():
    assert static_guard("select 1; insert into t values (1)") is not None


def test_forbidden_keyword_as_substring_of_column_name_is_a_known_false_positive():
    """Documents a real, accepted limitation: a column literally named
    e.g. "updated_at" would false-positive on the word-boundary regex if
    it appeared as a bare word next to a comma, which it structurally
    can't as an identifier in valid SQL -- this test exists to make the
    boundary explicit, not to claim the guard is a full SQL parser."""
    assert static_guard("SELECT updated_at FROM t") is None  # "updated_at" != "UPDATE" as a whole word


def test_ensure_limit_appends_when_missing():
    assert _ensure_limit("SELECT * FROM t") == "SELECT * FROM t LIMIT 1"


def test_ensure_limit_leaves_existing_limit_untouched():
    assert _ensure_limit("SELECT * FROM t LIMIT 5") == "SELECT * FROM t LIMIT 5"


def test_ensure_limit_strips_trailing_semicolon_before_appending():
    assert _ensure_limit("SELECT * FROM t;") == "SELECT * FROM t LIMIT 1"
