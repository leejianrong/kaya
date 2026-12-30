"""The cursor codec in ``app/api/paging.py``: no database needed."""

from datetime import UTC, datetime

import pytest
from fastapi import HTTPException

from app.api.paging import decode_cursor, encode_cursor


def test_a_list_cursor_round_trips_its_timestamp_and_id() -> None:
    stamp = datetime(2026, 1, 2, 3, 4, 5, 678901, tzinfo=UTC)

    assert decode_cursor(encode_cursor(None, stamp, 42), None) == (stamp, 42)


def test_a_search_cursor_round_trips_its_rank() -> None:
    assert decode_cursor(encode_cursor("reading", 0.0607927, 7), "reading") == (0.0607927, 7)


@pytest.mark.parametrize("term", [None, "other"])
def test_a_cursor_is_bound_to_the_term_it_was_minted_for(term: str | None) -> None:
    cursor = encode_cursor("reading", 0.5, 1)

    with pytest.raises(HTTPException) as failure:
        decode_cursor(cursor, term)

    assert failure.value.status_code == 400


@pytest.mark.parametrize("cursor", ["", "!!!", "e30", "bm90IGpzb24", "eyJxIjpudWxsLCJrIjpbMV19"])
def test_garbage_is_an_invalid_cursor_never_a_500(cursor: str) -> None:
    with pytest.raises(HTTPException) as failure:
        decode_cursor(cursor, None)

    assert failure.value.detail["error"]["code"] == "invalid_cursor"
