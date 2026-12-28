"""Keyset paging for ``GET /api/v1/notes`` (KAY-140, ADR 0015 precondition 3).

**Keyset, not offset.** The two list orders already end in ``id DESC`` (unique, immutable), so a
page is "rows strictly after the last one seen" and an insert between two requests can neither
repeat nor skip a row the way ``OFFSET`` would. The cursor is opaque to callers: urlsafe base64 of a
small JSON object, ``{"q": <term|null>, "k": [<sort key>, <id>]}``.

**The filter travels in the cursor.** A cursor minted for ``q=reading`` and replayed with another
term (or none) is a ``400 invalid_cursor``: one order's sort key means nothing in the other, and
silently restarting would hide the caller's bug. Without ``q`` the key is ``updated_at`` (ISO, with
microseconds); with ``q`` it is the ``ts_rank`` float (a float4: see ``after_key``).

``DEFAULT_LIMIT``/``MAX_LIMIT`` are the documented page sizes; pandan's ``X-Next-Cursor`` header is
mirrored alongside the in-body ``next_cursor`` so either style of client works.
"""

import base64
import binascii
import json
from datetime import datetime
from typing import Annotated, Any

from fastapi import HTTPException, Query, status
from sqlalchemy import ColumnElement, and_, cast, or_
from sqlalchemy.dialects.postgresql import REAL

from app.auth import error_body
from app.models import Note

DEFAULT_LIMIT = 50
MAX_LIMIT = 200

PageLimit = Annotated[
    int,
    Query(
        ge=1,
        le=MAX_LIMIT,
        description=f"Page size, 1-{MAX_LIMIT}. Default {DEFAULT_LIMIT}.",
    ),
]
PageCursor = Annotated[
    str | None,
    Query(description="Opaque `next_cursor` from the previous page, with the same `q`."),
]


def invalid_cursor() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=error_body(
            "invalid_cursor",
            "cursor is not valid for this request: pass the next_cursor of the previous page "
            "with the same q, or omit cursor to start from the top",
        ),
    )


def encode_cursor(
    term: str | None, key: float | datetime, note_id: int, scope: str = "notes"
) -> str:
    stamp = key.isoformat() if isinstance(key, datetime) else key
    raw = json.dumps({"q": term, "s": scope, "k": [stamp, note_id]}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(
    cursor: str, term: str | None, scope: str = "notes"
) -> tuple[float | datetime, int]:
    """The ``(sort key, id)`` to continue after, or ``400 invalid_cursor``. ``scope`` keeps a trash
    cursor (``"trash"``, KAY-139) from being replayed against the list and the reverse."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
        stamp, note_id = data["k"]
        if data["q"] != term or data["s"] != scope or type(note_id) is not int:
            raise invalid_cursor()
        key: float | datetime = float(stamp) if term is not None else datetime.fromisoformat(stamp)
    except HTTPException:
        raise
    except (binascii.Error, ValueError, KeyError, TypeError, UnicodeDecodeError) as failure:
        raise invalid_cursor() from failure
    return key, note_id


def after_key(sort_key: ColumnElement[Any], key: Any, note_id: int) -> ColumnElement[bool]:
    """Rows strictly after ``(key, note_id)`` in an order that is ``sort_key DESC, id DESC``."""
    if isinstance(key, float):
        # ts_rank is a float4 and psycopg hands it back as its shortest decimal, which is not the
        # same double; casting the bound value back to real makes equality exact again.
        key = cast(key, REAL)
    return or_(sort_key < key, and_(sort_key == key, Note.id < note_id))
