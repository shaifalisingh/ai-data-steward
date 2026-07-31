"""Pure: the VECTOR literal builder validates every value before
string-interpolating it into SQL -- same identifier-safety discipline as
the rest of this project, applied to embedding values instead of SQL
identifiers."""
import pytest

from steward.embeddings import _vector_literal


def test_builds_a_valid_literal_from_normal_floats():
    literal = _vector_literal([0.1, -0.2, 3.0])
    assert literal == "[0.1,-0.2,3.0]"


def test_rejects_nan():
    with pytest.raises(ValueError):
        _vector_literal([0.1, float("nan")])


def test_rejects_infinity():
    with pytest.raises(ValueError):
        _vector_literal([0.1, float("inf")])
    with pytest.raises(ValueError):
        _vector_literal([0.1, float("-inf")])


def test_rejects_non_numeric_value():
    with pytest.raises(ValueError):
        _vector_literal([0.1, "'; DROP TABLE x; --"])
