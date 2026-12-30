"""KAY-220: outline, `get_note(section=)`, `edit_section`, `append_to_note` over a mock API."""

import json

import httpx
import pytest
from test_writes import client_over

from kaya_client import ApiError, UsageError

NOTE = {
    "ref": "NOTE-7",
    "id": 7,
    "title": "Plan",
    "path": "p.md",
    "body": "# Plan\n\nintro\n\n## Goals\n\n- one\n\n## Risks\n\nnone\n",
    "created_at": "2026-12-01T00:00:00+00:00",
    "updated_at": "2026-12-02T00:00:00.123456+00:00",
}


def api(patch_status: int = 200):
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "GET":
            return httpx.Response(200, json=NOTE)
        if patch_status == 409:
            return httpx.Response(409, json={"error": {"code": "stale", "message": "moved on"}})
        return httpx.Response(200, json={**NOTE, **json.loads(request.content)})

    handle.seen = seen  # type: ignore[attr-defined]
    return handle


def test_outline_is_a_heading_map_not_the_body() -> None:
    payload = client_over(api()).note_outline("NOTE-7")
    assert payload.noun == "heading" and payload.columns == ("line", "level", "heading")
    assert [(r["line"], r["level"], r["heading"]) for r in payload.records] == [
        (1, 1, "Plan"),
        (5, 2, "Goals"),
        (9, 2, "Risks"),
    ]


def test_get_note_section_narrows_the_body() -> None:
    record = client_over(api()).get_note("NOTE-7", section="Goals").record
    assert record["body"] == "## Goals\n\n- one"
    assert record["title"] == "Plan"


def test_edit_section_reads_then_patches_the_body_guarded_by_the_read() -> None:
    handler = api()
    client_over(handler).edit_section("NOTE-7", "Goals", "- two")
    get, patch = handler.seen
    assert (get.method, patch.method) == ("GET", "PATCH")
    assert json.loads(patch.content) == {
        "body": "# Plan\n\nintro\n\n## Goals\n\n- two\n\n## Risks\n\nnone\n",
        "if_updated_at": NOTE["updated_at"],
    }


def test_a_callers_precondition_wins_over_the_read() -> None:
    handler = api()
    client_over(handler).append_to_note("NOTE-7", "tail", if_updated_at="2026-01-01T00:00:00Z")
    assert json.loads(handler.seen[1].content)["if_updated_at"] == "2026-01-01T00:00:00Z"


def test_append_with_a_section_and_format_pass_through() -> None:
    handler = api()
    client_over(handler).append_to_note("NOTE-7", "- three", section="Goals", format=True)
    sent = json.loads(handler.seen[1].content)
    assert "- one\n\n- three\n\n## Risks" in sent["body"] and sent["format"] is True


def test_an_unknown_heading_writes_nothing() -> None:
    handler = api()
    with pytest.raises(UsageError):
        client_over(handler).edit_section("NOTE-7", "Nope", "x")
    assert [r.method for r in handler.seen] == ["GET"]


def test_a_stale_write_is_the_409_unchanged() -> None:
    with pytest.raises(ApiError) as error:
        client_over(api(409)).append_to_note("NOTE-7", "x")
    assert error.value.status == 409
