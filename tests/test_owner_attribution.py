"""Pure: top-user selection + tie-break, given fixture rows -- no live
ACCESS_HISTORY needed."""
from steward.owner import SINGLE_USER_CAVEAT, _pick_top_user


def test_picks_highest_access_count():
    rows = [("alice", 5, 3), ("bob", 10, 4)]
    top_user, count, distinct = _pick_top_user(rows)
    assert top_user == "bob"
    assert count == 10


def test_tie_break_is_alphabetical_on_username():
    rows = [("zoe", 10, 1), ("alice", 10, 1)]
    top_user, _, _ = _pick_top_user(rows)
    assert top_user == "alice"


def test_single_row_returns_itself():
    rows = [("only_user", 3, 2)]
    assert _pick_top_user(rows) == ("only_user", 3, 2)


def test_single_user_caveat_text_is_present_for_readme_consistency():
    assert "single-user trial account" in SINGLE_USER_CAVEAT
