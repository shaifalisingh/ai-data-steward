"""Pure: SQL string builders (escaping, truncation) as pure functions --
no connection needed."""
from steward.catalog_writeback import COMMENT_MAX_CHARS, escape_sql_string


def test_single_quotes_are_doubled():
    assert escape_sql_string("O'Brien") == "O''Brien"


def test_internal_whitespace_and_newlines_collapsed():
    assert escape_sql_string("line one\nline   two\ttab") == "line one line two tab"


def test_long_text_truncated_with_marker():
    long_text = "a" * 3000
    result = escape_sql_string(long_text)
    assert len(result) <= COMMENT_MAX_CHARS
    assert result.endswith("...(truncated)")


def test_text_under_limit_not_truncated():
    text = "a short description"
    assert escape_sql_string(text) == text


def test_none_or_empty_handled_gracefully():
    assert escape_sql_string("") == ""
    assert escape_sql_string(None) == ""
