"""KAY-175 (ADR 0017): the workspace and member methods, against an ``httpx.MockTransport``.

What matters is the wire (the path, the verb, the exact body) and that a `204` becomes a record
rather than silence. Both are invisible in the returned payload alone.
"""

import json

import httpx
import pytest
from test_writes import client_over, recorder

from kaya_client import ApiError, Kind, UsageError

WS = {
    "id": 4,
    "name": "Team",
    "role": "owner",
    "created_at": "2026-12-01T00:00:00+00:00",
    "updated_at": "2026-12-01T00:00:00+00:00",
}
USER = "6f1c2c1e-0000-4000-8000-000000000001"
MEMBER = {"user_id": USER, "email": "a@b.co", "role": "editor", "created_at": WS["created_at"]}


def only(handler) -> httpx.Request:
    assert len(handler.seen) == 1
    return handler.seen[0]


def test_list_reads_a_bare_array_into_a_collection() -> None:
    handler = recorder(200, [WS])
    payload = client_over(handler).list_workspaces()

    assert (only(handler).method, only(handler).url.path) == ("GET", "/api/v1/workspaces")
    assert payload.kind is Kind.COLLECTION
    assert payload.noun == "workspace" and payload.envelope_key == "workspaces"
    assert payload.records == (WS,)
    assert payload.columns == ("id", "name", "role")


def test_get_one_is_an_entity_with_the_full_row() -> None:
    handler = recorder(200, WS)
    payload = client_over(handler).get_workspace(4)

    assert only(handler).url.path == "/api/v1/workspaces/4"
    assert payload.kind is Kind.ENTITY
    assert payload.columns == ("id", "name", "role", "created_at", "updated_at")


def test_create_posts_only_the_name() -> None:
    handler = recorder(201, WS)
    client_over(handler).create_workspace("Team")

    assert (only(handler).method, only(handler).url.path) == ("POST", "/api/v1/workspaces")
    assert json.loads(only(handler).content) == {"name": "Team"}


def test_delete_renders_the_204_as_a_record() -> None:
    handler = recorder(204)
    payload = client_over(handler).delete_workspace(4)

    assert (only(handler).method, only(handler).url.path) == ("DELETE", "/api/v1/workspaces/4")
    assert payload.record == {"id": 4, "deleted": True}


def test_list_members() -> None:
    handler = recorder(200, [MEMBER])
    payload = client_over(handler).list_members(4)

    assert only(handler).url.path == "/api/v1/workspaces/4/members"
    assert payload.noun == "member" and payload.records == (MEMBER,)
    assert payload.columns == ("user_id", "email", "role")


@pytest.mark.parametrize(
    ("who", "wire"),
    [({"email": "a@b.co"}, {"email": "a@b.co"}), ({"user_id": USER}, {"user_id": USER})],
)
def test_add_member_sends_exactly_one_identifier(who, wire) -> None:
    handler = recorder(201, MEMBER)
    client_over(handler).add_member(4, "editor", **who)

    assert (only(handler).method, only(handler).url.path) == (
        "POST",
        "/api/v1/workspaces/4/members",
    )
    assert json.loads(only(handler).content) == {**wire, "role": "editor"}


@pytest.mark.parametrize("who", [{}, {"email": "a@b.co", "user_id": USER}])
def test_add_member_refuses_both_or_neither_without_a_request(who) -> None:
    handler = recorder(201, MEMBER)
    with pytest.raises(UsageError):
        client_over(handler).add_member(4, "editor", **who)
    assert handler.seen == []


def test_set_role_patches_the_member_with_only_the_role() -> None:
    handler = recorder(200, {**MEMBER, "role": "viewer"})
    client_over(handler).set_member_role(4, USER, "viewer")

    assert (only(handler).method, only(handler).url.path) == (
        "PATCH",
        f"/api/v1/workspaces/4/members/{USER}",
    )
    assert json.loads(only(handler).content) == {"role": "viewer"}


def test_remove_member_renders_the_204_as_a_record() -> None:
    handler = recorder(204)
    payload = client_over(handler).remove_member(4, USER)

    assert (only(handler).method, only(handler).url.path) == (
        "DELETE",
        f"/api/v1/workspaces/4/members/{USER}",
    )
    assert payload.record == {"workspace_id": 4, "user_id": USER, "removed": True}


def test_a_user_id_is_one_path_segment() -> None:
    handler = recorder(204)
    client_over(handler).remove_member(4, "../x?y")

    assert only(handler).url.raw_path == b"/api/v1/workspaces/4/members/..%2Fx%3Fy"


def test_the_apis_409_for_the_last_owner_surfaces_untouched() -> None:
    body = {"error": {"code": "last_owner", "message": "a workspace must keep at least one owner"}}
    with pytest.raises(ApiError) as caught:
        client_over(recorder(409, body)).set_member_role(4, USER, "viewer")
    assert caught.value.status == 409


def test_whoami_reads_me() -> None:
    handler = recorder(200, {"user_id": USER, "email": "a@b.co"})
    payload = client_over(handler).whoami()

    assert (only(handler).method, only(handler).url.path) == ("GET", "/api/v1/me")
    assert payload.record["user_id"] == USER


def test_leave_is_whoami_then_remove_member() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "GET":
            return httpx.Response(200, json={"user_id": USER, "email": "a@b.co"})
        return httpx.Response(204)

    seen: list[httpx.Request] = []
    payload = client_over(handler).leave_workspace(4)

    assert [(r.method, r.url.path) for r in seen] == [
        ("GET", "/api/v1/me"),
        ("DELETE", f"/api/v1/workspaces/4/members/{USER}"),
    ]
    assert payload.record["removed"] is True


def test_move_note_to_a_workspace_and_to_personal_put_the_container_on_the_wire() -> None:
    into = recorder(200, {"ref": "NOTE-1", "workspace_id": 4})
    client_over(into).move_note("NOTE-1", workspace_id=4)
    assert json.loads(only(into).content) == {"workspace_id": 4}

    out = recorder(200, {"ref": "NOTE-1", "workspace_id": None})
    client_over(out).move_note("NOTE-1", personal=True)
    assert json.loads(only(out).content) == {"workspace_id": None}

    both = recorder(200, {})
    with pytest.raises(UsageError):
        client_over(both).move_note("NOTE-1", workspace_id=4, personal=True)
    assert both.seen == []


# --- KAY-175: the container filter on list reads ---------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "query"),
    [
        ({}, ""),
        ({"workspace_id": 4}, "workspace_id=4"),
        ({"personal": True}, "workspace_id=personal"),
        ({"workspace_id": 4, "cursor": "c", "limit": 5}, "workspace_id=4&cursor=c&limit=5"),
    ],
)
@pytest.mark.parametrize("method", ["list_notes", "list_trash"])
def test_list_reads_send_the_filter_only_when_named(method: str, kwargs: dict, query: str) -> None:
    handler = recorder(200, {"notes": [], "next_cursor": None})
    getattr(client_over(handler), method)(**kwargs)

    assert only(handler).url.query.decode() == query


def test_a_search_keeps_q_first_and_adds_the_filter() -> None:
    handler = recorder(200, {"notes": [], "next_cursor": None})
    client_over(handler).list_notes("x", personal=True)

    assert only(handler).url.query.decode() == "q=x&workspace_id=personal"


@pytest.mark.parametrize("method", ["list_notes", "list_trash"])
def test_naming_a_workspace_and_personal_is_a_usage_error(method: str) -> None:
    handler = recorder(200, {"notes": []})
    with pytest.raises(UsageError):
        getattr(client_over(handler), method)(workspace_id=4, personal=True)
    assert handler.seen == []
