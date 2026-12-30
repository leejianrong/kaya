# ruff: noqa: F811
"""``/api/v1/workspaces`` over real HTTP and Postgres (ADR 0017, KAY-175).

alice owns Platform, bob is its editor, carol its viewer; dave belongs to nothing.

**No `import app.*` at module top** (see `tests/integration/conftest.py`).
"""

import uuid
from typing import Any

import pytest

from tests.integration.test_workspace_access_api import (  # noqa: F811
    ALICE,
    BOB,
    CAROL,
    DAVE,
    PLATFORM,
    auth,
    create,
    world,  # noqa: F401  (the fixture)
)

W = "/api/v1/workspaces"


def call(world: dict[str, Any], who: str, method: str, path: str, **kw: Any) -> Any:
    return world["client"].request(method, path, headers=auth(world, who), **kw)


def test_list_shows_only_my_workspaces_with_my_role(world: dict[str, Any]) -> None:
    rows = {w["id"]: w["role"] for w in call(world, "carol", "GET", W).json()}
    assert rows == {PLATFORM: "viewer"}
    assert call(world, "dave", "GET", W).json() == []


def test_create_makes_the_caller_the_owner(world: dict[str, Any]) -> None:
    made = call(world, "dave", "POST", W, json={"name": "  Mine "})
    assert made.status_code == 201, made.text
    assert made.json()["role"] == "owner"
    assert made.json()["name"] == "Mine"
    assert call(world, "dave", "GET", f"{W}/{made.json()['id']}").status_code == 200


def test_a_stranger_gets_404_and_a_viewer_gets_403_on_manage(world: dict[str, Any]) -> None:
    assert call(world, "dave", "GET", f"{W}/{PLATFORM}").status_code == 404
    refused = call(world, "carol", "PATCH", f"{W}/{PLATFORM}", json={"name": "x"})
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "workspace_forbidden"
    assert call(world, "bob", "DELETE", f"{W}/{PLATFORM}").status_code == 403


def test_an_owner_renames(world: dict[str, Any]) -> None:
    renamed = call(world, "alice", "PATCH", f"{W}/{PLATFORM}", json={"name": "Platform team"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Platform team"


def test_delete_is_refused_while_notes_remain(world: dict[str, Any]) -> None:
    assert create(world, "alice", "n", workspace_id=PLATFORM).status_code == 201
    refused = call(world, "alice", "DELETE", f"{W}/{PLATFORM}")
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "workspace_not_empty"


def test_an_empty_workspace_deletes_with_its_members(world: dict[str, Any]) -> None:
    assert call(world, "alice", "DELETE", f"{W}/{PLATFORM}").status_code == 204
    assert call(world, "bob", "GET", f"{W}/{PLATFORM}").status_code == 404


def test_any_member_lists_members_a_stranger_cannot(world: dict[str, Any]) -> None:
    rows = call(world, "carol", "GET", f"{W}/{PLATFORM}/members").json()
    assert {(r["email"], r["role"]) for r in rows} == {
        ("alice@example.com", "owner"),
        ("bob@example.com", "editor"),
        ("carol@example.com", "viewer"),
    }
    assert call(world, "dave", "GET", f"{W}/{PLATFORM}/members").status_code == 404


def test_add_by_email_and_by_id(world: dict[str, Any]) -> None:
    by_email = call(
        world, "alice", "POST", f"{W}/{PLATFORM}/members",
        json={"email": "DAVE@example.com", "role": "viewer"},
    )  # fmt: skip
    assert by_email.status_code == 201, by_email.text
    assert by_email.json()["user_id"] == str(DAVE)
    again = call(
        world, "alice", "POST", f"{W}/{PLATFORM}/members",
        json={"user_id": str(DAVE), "role": "editor"},
    )  # fmt: skip
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_a_member"


def test_adding_needs_owner_and_a_known_account(world: dict[str, Any]) -> None:
    body = {"email": "dave@example.com", "role": "viewer"}
    assert call(world, "bob", "POST", f"{W}/{PLATFORM}/members", json=body).status_code == 403
    unknown = call(
        world, "alice", "POST", f"{W}/{PLATFORM}/members",
        json={"email": "nobody@example.com", "role": "viewer"},
    )  # fmt: skip
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "account_not_found"


@pytest.mark.parametrize(
    "body",
    [
        {"role": "viewer"},
        {"email": "dave@example.com", "user_id": str(DAVE), "role": "viewer"},
        {"email": "dave@example.com", "role": "admin"},
    ],
)
def test_a_malformed_add_is_422(world: dict[str, Any], body: dict[str, Any]) -> None:
    assert call(world, "alice", "POST", f"{W}/{PLATFORM}/members", json=body).status_code == 422


def test_change_a_role_and_the_last_owner_is_protected(world: dict[str, Any]) -> None:
    up = call(world, "alice", "PATCH", f"{W}/{PLATFORM}/members/{BOB}", json={"role": "owner"})
    assert up.status_code == 200 and up.json()["role"] == "owner"
    # alice may now step down because bob is also an owner...
    down = call(world, "alice", "PATCH", f"{W}/{PLATFORM}/members/{ALICE}", json={"role": "viewer"})
    assert down.status_code == 200
    # ...but bob is the last owner and cannot demote himself.
    last = call(world, "bob", "PATCH", f"{W}/{PLATFORM}/members/{BOB}", json={"role": "editor"})
    assert last.status_code == 409
    assert last.json()["error"]["code"] == "last_owner"


def test_remove_and_leave(world: dict[str, Any]) -> None:
    # A viewer may leave on their own, may not remove anyone else.
    assert call(world, "carol", "DELETE", f"{W}/{PLATFORM}/members/{BOB}").status_code == 403
    assert call(world, "carol", "DELETE", f"{W}/{PLATFORM}/members/{CAROL}").status_code == 204
    assert call(world, "carol", "GET", f"{W}/{PLATFORM}").status_code == 404
    # The owner removes an editor, but cannot remove themselves as the last owner.
    assert call(world, "alice", "DELETE", f"{W}/{PLATFORM}/members/{BOB}").status_code == 204
    stuck = call(world, "alice", "DELETE", f"{W}/{PLATFORM}/members/{ALICE}")
    assert stuck.status_code == 409
    missing = call(world, "alice", "DELETE", f"{W}/{PLATFORM}/members/{uuid.uuid4()}")
    assert missing.status_code == 404


def test_a_read_token_cannot_write(world: dict[str, Any]) -> None:
    from tests.integration.test_workspace_access_api import _mint

    read = _mint(ALICE, scope="read")
    refused = world["client"].post(
        W, json={"name": "x"}, headers={"Authorization": f"Bearer {read}"}
    )
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "insufficient_scope"
