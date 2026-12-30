# ruff: noqa: F811  (the imported `world` fixture is re-declared as a test parameter)
"""``?workspace_id=`` on ``GET /notes``, ``/notes/trash`` and ``/graph`` (KAY-175).

Reuses the access suite's world: alice owns Platform, bob edits it, carol views it, dave is in no
workspace. Alice also has personal notes.

**No `import app.*` at module top** (see `tests/integration/conftest.py`).
"""

from typing import Any

from tests.integration.test_workspace_access_api import (  # noqa: F401
    DESIGN,
    NOTES,
    PLATFORM,
    auth,
    create,
    shared_note,
    world,
)

GRAPH = "/api/v1/graph"
TRASH = "/api/v1/notes/trash"


def get(world: dict[str, Any], who: str, url: str, **params: Any) -> Any:
    return world["client"].get(url, params=params, headers=auth(world, who))


def titles(response: Any) -> list[str]:
    assert response.status_code == 200, response.text
    return [note["title"] for note in response.json()["notes"]]


def seed(world: dict[str, Any]) -> None:
    create(world, "alice", "mine")
    shared_note(world, "team")


def test_no_filter_is_everything_visible(world: dict[str, Any]) -> None:
    seed(world)
    assert sorted(titles(get(world, "alice", NOTES))) == ["mine", "team"]


def test_a_workspace_id_narrows_to_that_workspace(world: dict[str, Any]) -> None:
    seed(world)
    assert titles(get(world, "alice", NOTES, workspace_id=PLATFORM)) == ["team"]
    assert titles(get(world, "carol", NOTES, workspace_id=PLATFORM)) == ["team"]


def test_personal_narrows_to_the_personal_space(world: dict[str, Any]) -> None:
    seed(world)
    assert titles(get(world, "alice", NOTES, workspace_id="personal")) == ["mine"]
    assert titles(get(world, "bob", NOTES, workspace_id="personal")) == []


def test_search_composes_with_the_filter(world: dict[str, Any]) -> None:
    create(world, "alice", "alpha personal")
    shared_note(world, "alpha shared")
    found = get(world, "alice", NOTES, q="alpha", workspace_id="personal")
    assert titles(found) == ["alpha personal"]


def test_a_workspace_you_are_not_in_is_a_404_whether_or_not_it_exists(
    world: dict[str, Any],
) -> None:
    for url in (NOTES, TRASH, GRAPH):
        for target in (PLATFORM, DESIGN, 999_999):
            if url != NOTES and target == PLATFORM:
                continue
            who = "dave" if target == PLATFORM else "alice"
            refused = get(world, who, url, workspace_id=target)
            assert refused.status_code == 404, (url, target, refused.text)
            assert refused.json()["error"]["code"] == "workspace_not_found"


def test_a_malformed_filter_is_a_400(world: dict[str, Any]) -> None:
    for bad in ("", "none", "-1", "1.5", "99999999999999"):
        refused = get(world, "alice", NOTES, workspace_id=bad)
        assert refused.status_code == 400, bad
        assert refused.json()["error"]["code"] == "invalid_workspace_filter"


def test_the_cursor_is_bound_to_the_filter(world: dict[str, Any]) -> None:
    for n in range(3):
        create(world, "alice", f"p{n}")
        shared_note(world, f"w{n}")
    first = get(world, "alice", NOTES, workspace_id=PLATFORM, limit=2)
    cursor = first.json()["next_cursor"]
    assert cursor
    rest = get(world, "alice", NOTES, workspace_id=PLATFORM, limit=2, cursor=cursor)
    assert titles(first) + titles(rest) == ["w2", "w1", "w0"]
    for other in ({"workspace_id": "personal"}, {}):
        replay = get(world, "alice", NOTES, limit=2, cursor=cursor, **other)
        assert replay.status_code == 400
        assert replay.json()["error"]["code"] == "invalid_cursor"
    unfiltered = get(world, "alice", NOTES, limit=2).json()["next_cursor"]
    replay = get(world, "alice", NOTES, limit=2, cursor=unfiltered, workspace_id=PLATFORM)
    assert replay.status_code == 400


def test_the_trash_takes_the_filter_and_binds_its_cursor(world: dict[str, Any]) -> None:
    mine = create(world, "alice", "mine").json()["ref"]
    team = [shared_note(world, f"t{n}") for n in range(2)]
    for ref in (mine, *team):
        assert world["client"].delete(f"{NOTES}/{ref}", headers=auth(world, "alice")).status_code
    assert titles(get(world, "alice", TRASH, workspace_id="personal")) == ["mine"]
    first = get(world, "alice", TRASH, workspace_id=PLATFORM, limit=1)
    assert titles(first) == ["t1"]
    cursor = first.json()["next_cursor"]
    assert titles(get(world, "alice", TRASH, workspace_id=PLATFORM, limit=1, cursor=cursor)) == [
        "t0"
    ]
    replay = get(world, "alice", TRASH, workspace_id="personal", cursor=cursor)
    assert replay.status_code == 400


def test_graph_nodes_carry_workspace_id_and_the_filter_narrows(world: dict[str, Any]) -> None:
    create(world, "alice", "hub", body="[[mine two]]")
    create(world, "alice", "mine two")
    shared_note(world, "team a", body="[[team b]]")
    shared_note(world, "team b")
    everything = get(world, "alice", GRAPH).json()
    assert {n["title"]: n["workspace_id"] for n in everything["nodes"]} == {
        "hub": None,
        "mine two": None,
        "team a": PLATFORM,
        "team b": PLATFORM,
    }
    assert len(everything["edges"]) == 2
    team = get(world, "alice", GRAPH, workspace_id=PLATFORM).json()
    assert {n["title"] for n in team["nodes"]} == {"team a", "team b"}
    assert len(team["edges"]) == 1
    personal = get(world, "alice", GRAPH, workspace_id="personal").json()
    assert {n["title"] for n in personal["nodes"]} == {"hub", "mine two"}
    assert len(personal["edges"]) == 1
