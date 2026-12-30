# ruff: noqa: F811
"""``PATCH /notes/{ref}`` with ``workspace_id`` and ``GET /me`` (ADR 0017's amendment, KAY-175).

Reuses the access world: alice owns Platform, bob edits it, carol views it, dave is nobody. Platform
is 501; Design (502) has no members.

**No `import app.*` at module top** (see `tests/integration/conftest.py`).
"""

from typing import Any

from tests.integration.test_workspace_access_api import (  # noqa: F401
    ALICE,
    DESIGN,
    NOTES,
    PLATFORM,
    auth,
    create,
    shared_note,
    world,
)


def move(world: dict[str, Any], who: str, ref: str, workspace_id: int | None) -> Any:
    return world["client"].patch(
        f"{NOTES}/{ref}", json={"workspace_id": workspace_id}, headers=auth(world, who)
    )


def links(world: dict[str, Any], who: str, ref: str) -> list[dict[str, Any]]:
    got = world["client"].get(f"{NOTES}/{ref}/links", headers=auth(world, who))
    assert got.status_code == 200, got.text
    return got.json()["links"]


def test_whoami(world: dict[str, Any]) -> None:
    got = world["client"].get("/api/v1/me", headers=auth(world, "alice"))

    assert got.status_code == 200
    assert got.json() == {"user_id": str(ALICE), "email": "alice@example.com"}


def test_a_personal_note_moves_into_a_workspace_and_back_keeping_ref_and_path(
    world: dict[str, Any],
) -> None:
    made = create(world, "alice", "n", path="a/b").json()

    into = move(world, "alice", made["ref"], PLATFORM)
    assert into.status_code == 200, into.text
    assert (into.json()["ref"], into.json()["path"]) == (made["ref"], "a/b")
    assert into.json()["workspace_id"] == PLATFORM
    # Now a workspace note: bob can read it, dave cannot.
    assert (
        world["client"].get(f"{NOTES}/{made['ref']}", headers=auth(world, "bob")).status_code == 200
    )

    out = move(world, "alice", made["ref"], None)
    assert out.status_code == 200
    assert out.json()["workspace_id"] is None
    assert (
        world["client"].get(f"{NOTES}/{made['ref']}", headers=auth(world, "bob")).status_code == 403
    )


def test_moving_to_the_current_container_changes_nothing(world: dict[str, Any]) -> None:
    made = create(world, "alice", "n").json()

    same = move(world, "alice", made["ref"], None)

    assert same.status_code == 200
    assert same.json()["updated_at"] == made["updated_at"]


def test_the_destination_needs_write(world: dict[str, Any]) -> None:
    made = create(world, "alice", "n").json()

    for target in (DESIGN, 999_999):  # not a member, and absent: the same refusal
        refused = move(world, "alice", made["ref"], target)
        assert refused.status_code == 403
        assert refused.json()["error"]["code"] == "workspace_forbidden"

    carol_note = create(world, "carol", "c").json()  # carol is only a viewer of Platform
    refused = move(world, "carol", carol_note["ref"], PLATFORM)
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "workspace_forbidden"


def test_leaving_a_workspace_needs_manage_on_it(world: dict[str, Any]) -> None:
    ref = shared_note(world)

    for who in ("bob", "carol"):  # editor, viewer
        assert move(world, who, ref, None).status_code == 403
    assert move(world, "dave", ref, None).status_code == 403  # a stranger
    assert (
        world["client"].get(f"{NOTES}/{ref}", headers=auth(world, "bob")).json()["workspace_id"]
        == PLATFORM
    )

    assert move(world, "alice", ref, None).status_code == 200


def test_someone_elses_personal_note_and_a_missing_note(world: dict[str, Any]) -> None:
    made = create(world, "alice", "n").json()

    assert move(world, "bob", made["ref"], PLATFORM).status_code == 403
    assert move(world, "alice", "NOTE-999999", PLATFORM).status_code == 404


def test_links_are_re_resolved_inside_the_new_container(world: dict[str, Any]) -> None:
    mover = create(world, "alice", "mover", body="see [[friend]]").json()
    friend_personal = create(world, "alice", "friend").json()
    friend_shared = create(world, "alice", "friend", workspace_id=PLATFORM).json()
    waiting = create(world, "alice", "waiting", body="[[mover]]", workspace_id=PLATFORM).json()

    def resolved(ref: str) -> list[Any]:
        return [link["resolved_ref"] for link in links(world, "alice", ref)]

    assert resolved(mover["ref"]) == [friend_personal["ref"]]
    assert resolved(waiting["ref"]) == [None]  # a different container

    assert move(world, "alice", mover["ref"], PLATFORM).status_code == 200

    # Outgoing: now resolves among Platform's notes. Incoming: the waiting note finds it.
    assert resolved(mover["ref"]) == [friend_shared["ref"]]
    assert resolved(waiting["ref"]) == [mover["ref"]]

    assert move(world, "alice", mover["ref"], None).status_code == 200

    assert resolved(mover["ref"]) == [friend_personal["ref"]]
    assert resolved(waiting["ref"]) == [None]
    back = world["client"].get(f"{NOTES}/{mover['ref']}/backlinks", headers=auth(world, "alice"))
    assert back.json()["notes"] == []
