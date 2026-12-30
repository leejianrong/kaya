"""A token's workspace allow-list over real HTTP and real Postgres (ADR 0020, KAY-176).

**alice** owns two workspaces, PLATFORM and DESIGN, and has personal notes; **bob** is a member of
neither. Alice mints tokens narrowed to PLATFORM (with and without her personal notes) and the tests
drive every route family with them. The standard throughout: a narrowed token behaves as though the
account were *not a member* of what it is narrowed away from, and never reaches more than the
account does. An un-narrowed token is today's behaviour, checked last.

**No `import app.*` at module top** (see `tests/integration/conftest.py`).
"""

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

BACKEND_ROOT = Path(__file__).resolve().parents[2]

NOTES = "/api/v1/notes"
ALICE = uuid.UUID("a1111111-1111-4111-8111-111111111111")
BOB = uuid.UUID("b2222222-2222-4222-8222-222222222222")
PLATFORM = 501
DESIGN = 502
WORD = "zebracrossing"


def _alembic_config() -> Any:
    from alembic.config import Config

    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return config


def _mint(account_id: uuid.UUID, *, allow: list[int] | None = None, personal: bool = True) -> str:
    from app.config import get_settings
    from app.db import get_sessionmaker
    from app.identity.pat import PersonalAccessToken, generate_token

    raw, prefix, token_hash = generate_token(get_settings().kaya_auth_secret)
    with get_sessionmaker()() as session:
        session.add(
            PersonalAccessToken(
                user_id=account_id,
                name="t",
                token_hash=token_hash,
                token_prefix=prefix,
                workspace_allow=allow,
                allow_personal=personal,
            )
        )
        session.commit()
    return raw


@pytest.fixture
def world(database_url: str) -> Iterator[dict[str, Any]]:
    from alembic import command
    from fastapi.testclient import TestClient

    from app.db import get_sessionmaker
    from app.identity.current_user import get_current_active_user
    from app.identity.models import KayaAccount
    from app.main import app
    from tests.integration.auth_helpers import seed_kaya_account

    command.upgrade(_alembic_config(), "head")

    def empty() -> None:
        with get_sessionmaker()() as session:
            session.execute(
                text(
                    "TRUNCATE TABLE device_authorization, note_link, note, workspace, "
                    "personal_access_token, kaya_account CASCADE"
                )
            )
            session.commit()

    empty()
    with get_sessionmaker()() as session:
        for account, name in ((ALICE, "alice"), (BOB, "bob")):
            seed_kaya_account(session, id=account, email=f"{name}@example.com")
        for workspace in (PLATFORM, DESIGN):
            session.execute(
                text("INSERT INTO workspace (id, name) VALUES (:i, 'w')"), {"i": workspace}
            )
            session.execute(
                text(
                    "INSERT INTO workspace_member (workspace_id, user_id, role) "
                    "VALUES (:w, :u, 'owner')"
                ),
                {"w": workspace, "u": ALICE},
            )
        session.commit()
        alice = session.get(KayaAccount, ALICE)

    app.dependency_overrides[get_current_active_user] = lambda: alice
    tokens = {
        "full": _mint(ALICE),
        "platform": _mint(ALICE, allow=[PLATFORM]),
        "platform_only": _mint(ALICE, allow=[PLATFORM], personal=False),
        "personal_only": _mint(ALICE, allow=[]),
        "bob": _mint(BOB),
    }
    try:
        with TestClient(app) as client:
            yield {"client": client, "tokens": tokens}
    finally:
        app.dependency_overrides.clear()
        empty()


def h(world: dict[str, Any], who: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {world['tokens'][who]}"}


def make(world: dict[str, Any], title: str, **extra: Any) -> str:
    """A note written with alice's full token; returns its ref."""
    made = world["client"].post(
        NOTES, json={"title": title, "body": WORD, **extra}, headers=h(world, "full")
    )
    assert made.status_code == 201, made.text
    return made.json()["ref"]


@pytest.fixture
def notes(world: dict[str, Any]) -> dict[str, str]:
    return {
        "mine": make(world, "mine"),
        "platform": make(world, "platform note", workspace_id=PLATFORM),
        "design": make(world, "design note", workspace_id=DESIGN),
    }


def titles(response: Any) -> set[str]:
    assert response.status_code == 200, response.text
    return {n["title"] for n in response.json()["notes"]}


# --- reads --------------------------------------------------------------------------------------


def test_a_list_holds_only_what_the_allow_list_reaches(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    get = lambda who: world["client"].get(NOTES, headers=h(world, who))  # noqa: E731

    assert titles(get("full")) == {"mine", "platform note", "design note"}
    assert titles(get("platform")) == {"mine", "platform note"}
    assert titles(get("platform_only")) == {"platform note"}
    assert titles(get("personal_only")) == {"mine"}


def test_search_respects_the_allow_list(world: dict[str, Any], notes: dict[str, str]) -> None:
    found = world["client"].get(NOTES, params={"q": WORD}, headers=h(world, "platform_only"))

    assert titles(found) == {"platform note"}


def test_the_graph_and_trash_respect_the_allow_list(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    client = world["client"]
    for ref in notes.values():
        assert client.delete(f"{NOTES}/{ref}", headers=h(world, "full")).status_code == 204

    assert titles(client.get("/api/v1/notes/trash", headers=h(world, "full"))) == {
        "mine",
        "platform note",
        "design note",
    }
    assert titles(client.get("/api/v1/notes/trash", headers=h(world, "platform_only"))) == {
        "platform note"
    }


def test_the_graph_nodes_respect_the_allow_list(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    graph = world["client"].get("/api/v1/graph", headers=h(world, "platform_only")).json()

    assert {n["title"] for n in graph["nodes"]} == {"platform note"}


def test_a_note_outside_the_list_is_refused_as_a_non_member_is(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    client = world["client"]
    for path in ("", "/links", "/backlinks", "/versions"):
        narrowed = client.get(f"{NOTES}/{notes['design']}{path}", headers=h(world, "platform"))
        stranger = client.get(f"{NOTES}/{notes['design']}{path}", headers=h(world, "bob"))

        assert (narrowed.status_code, narrowed.json()) == (stranger.status_code, stranger.json())
        assert narrowed.status_code == 403, path
    # ...while the same token still reads what it is allowed.
    assert (
        client.get(f"{NOTES}/{notes['platform']}", headers=h(world, "platform")).status_code == 200
    )


def test_personal_notes_are_refused_to_a_token_that_dropped_them(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    refused = world["client"].get(f"{NOTES}/{notes['mine']}", headers=h(world, "platform_only"))

    assert refused.status_code == 403


def test_the_container_filter_cannot_name_what_the_token_cannot_reach(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    client = world["client"]

    assert (
        client.get(NOTES, params={"workspace_id": DESIGN}, headers=h(world, "platform")).status_code
        == 404
    )
    assert (
        client.get(
            NOTES, params={"workspace_id": "personal"}, headers=h(world, "platform_only")
        ).status_code
        == 404
    )
    assert titles(
        client.get(NOTES, params={"workspace_id": PLATFORM}, headers=h(world, "platform"))
    ) == {"platform note"}


# --- writes -------------------------------------------------------------------------------------


def test_writes_outside_the_list_are_refused(world: dict[str, Any], notes: dict[str, str]) -> None:
    client = world["client"]
    edit = client.patch(
        f"{NOTES}/{notes['design']}", json={"title": "x"}, headers=h(world, "platform")
    )
    delete = client.delete(f"{NOTES}/{notes['design']}", headers=h(world, "platform"))
    create = client.post(
        NOTES, json={"title": "x", "workspace_id": DESIGN}, headers=h(world, "platform")
    )
    folder = client.post(
        f"{NOTES}/move-folder",
        json={"source": "a", "target": "b", "workspace_id": DESIGN},
        headers=h(world, "platform"),
    )

    assert [edit.status_code, delete.status_code, create.status_code, folder.status_code] == [
        403,
        403,
        403,
        403,
    ]
    assert client.get(f"{NOTES}/{notes['design']}", headers=h(world, "full")).json()["title"] == (
        "design note"
    )


def test_a_token_that_dropped_personal_notes_cannot_write_there(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    client = world["client"]
    headers = h(world, "platform_only")

    assert client.post(NOTES, json={"title": "x"}, headers=headers).json()["error"]["code"] == (
        "token_not_allowed"
    )
    assert (
        client.post(
            f"{NOTES}/move-folder", json={"source": "a", "target": "b"}, headers=headers
        ).status_code
        == 403
    )


def test_an_allow_listed_token_cannot_widen_itself_by_moving_a_note(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    client = world["client"]

    into_design = client.patch(
        f"{NOTES}/{notes['platform']}", json={"workspace_id": DESIGN}, headers=h(world, "platform")
    )
    out_of_design = client.patch(
        f"{NOTES}/{notes['design']}", json={"workspace_id": PLATFORM}, headers=h(world, "platform")
    )
    into_personal = client.patch(
        f"{NOTES}/{notes['platform']}",
        json={"workspace_id": None},
        headers=h(world, "platform_only"),
    )

    assert [into_design.status_code, out_of_design.status_code, into_personal.status_code] == [
        403,
        403,
        403,
    ]
    full = client.get(f"{NOTES}/{notes['platform']}", headers=h(world, "full")).json()
    assert full["workspace_id"] == PLATFORM


def test_a_note_inside_the_list_is_fully_writable(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    client = world["client"]

    edited = client.patch(
        f"{NOTES}/{notes['platform']}", json={"title": "renamed"}, headers=h(world, "platform")
    )
    made = client.post(
        NOTES, json={"title": "fresh", "workspace_id": PLATFORM}, headers=h(world, "platform")
    )

    assert edited.status_code == 200
    assert made.status_code == 201


# --- workspace endpoints ------------------------------------------------------------------------


def test_the_workspace_endpoints_respect_the_allow_list(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    client = world["client"]
    headers = h(world, "platform")

    listed = client.get("/api/v1/workspaces", headers=headers).json()
    assert [w["id"] for w in listed] == [PLATFORM]

    for method, path, body in (
        ("get", f"/api/v1/workspaces/{DESIGN}", None),
        ("get", f"/api/v1/workspaces/{DESIGN}/members", None),
        ("post", f"/api/v1/workspaces/{DESIGN}/members", {"user_id": str(BOB), "role": "viewer"}),
        ("patch", f"/api/v1/workspaces/{DESIGN}", {"name": "x"}),
        ("delete", f"/api/v1/workspaces/{DESIGN}/members/{ALICE}", None),
        ("delete", f"/api/v1/workspaces/{DESIGN}", None),
    ):
        refused = getattr(client, method)(path, headers=headers, **({"json": body} if body else {}))
        assert refused.status_code == 404, (method, path)
    assert client.get(f"/api/v1/workspaces/{PLATFORM}/members", headers=headers).status_code == 200


def test_a_narrowed_token_cannot_create_a_workspace(world: dict[str, Any]) -> None:
    refused = world["client"].post(
        "/api/v1/workspaces", json={"name": "new"}, headers=h(world, "platform")
    )

    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "token_not_allowed"


# --- no allow-list is today's behaviour ---------------------------------------------------------


def test_a_token_without_an_allow_list_reaches_everything_its_account_does(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    client = world["client"]

    assert titles(client.get(NOTES, headers=h(world, "full"))) == {
        "mine",
        "platform note",
        "design note",
    }
    assert client.get("/api/v1/workspaces", headers=h(world, "full")).json()[1]["id"] == DESIGN


def test_an_allow_listed_id_the_account_is_not_a_member_of_grants_nothing(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    """The list is an intersection with memberships, never a grant."""
    bob_wide = _mint(BOB, allow=[PLATFORM, DESIGN])
    seen = world["client"].get(NOTES, headers={"Authorization": f"Bearer {bob_wide}"})

    assert titles(seen) == set()


# --- minting ------------------------------------------------------------------------------------


def test_the_tokens_page_mints_and_lists_a_narrowed_token(world: dict[str, Any]) -> None:
    client = world["client"]
    created = client.post(
        "/api/v1/tokens",
        json={"name": "agent", "workspace_allow": [PLATFORM, PLATFORM], "allow_personal": False},
    )

    assert created.status_code == 201, created.text
    assert created.json()["workspace_allow"] == [PLATFORM]
    assert created.json()["allow_personal"] is False
    narrowed = created.json()["token"]
    assert client.get(NOTES, headers={"Authorization": f"Bearer {narrowed}"}).status_code == 200
    listed = [t for t in client.get("/api/v1/tokens").json() if t["name"] == "agent"]
    assert listed[0]["workspace_allow"] == [PLATFORM]


def test_a_workspace_the_account_is_not_in_is_a_422_not_a_silent_no_op(
    world: dict[str, Any],
) -> None:
    client = world["client"]

    refused = client.post("/api/v1/tokens", json={"name": "x", "workspace_allow": [999999]})

    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "unknown_workspace"


def test_a_token_that_reaches_nothing_is_refused(world: dict[str, Any]) -> None:
    refused = world["client"].post(
        "/api/v1/tokens", json={"name": "x", "workspace_allow": [], "allow_personal": False}
    )

    assert refused.status_code == 422


def test_the_device_flow_carries_the_consent_choice_into_the_token_and_its_refresh(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    client = world["client"]
    from app.identity.device_flow import poll_throttle

    poll_throttle._last_polled_at.clear()
    code = client.post(
        "/auth/device/code", json={"scope": "write", "workspace_allow": [PLATFORM, DESIGN]}
    ).json()
    shown = client.get(f"/auth/device/{code['user_code']}").json()
    assert shown["workspace_allow"] == [PLATFORM, DESIGN]  # the CLI's ask, pre-selected

    approved = client.post(
        f"/auth/device/{code['user_code']}/approve",
        json={"workspace_allow": [PLATFORM], "allow_personal": False},
    )  # the person narrowed it further on the consent screen
    assert approved.status_code == 200, approved.text
    minted = client.post("/auth/device/token", json={"device_code": code["device_code"]}).json()

    assert minted["workspace_allow"] == [PLATFORM]
    assert minted["allow_personal"] is False
    bearer = {"Authorization": f"Bearer {minted['token']}"}
    assert titles(client.get(NOTES, headers=bearer)) == {"platform note"}

    rotated = client.post(
        "/auth/device/token",
        json={
            "grant_type": "refresh_token",
            "refresh_token": minted["refresh_token"],
            "client_id": "kaya-cli",
        },
    )
    assert rotated.status_code == 200, rotated.text
    again = {"Authorization": f"Bearer {rotated.json()['access_token']}"}
    assert titles(client.get(NOTES, headers=again)) == {"platform note"}


def test_approving_without_a_body_keeps_what_the_cli_asked_for(
    world: dict[str, Any], notes: dict[str, str]
) -> None:
    client = world["client"]
    from app.identity.device_flow import poll_throttle

    poll_throttle._last_polled_at.clear()
    code = client.post(
        "/auth/device/code", json={"workspace_allow": [DESIGN], "allow_personal": False}
    ).json()
    assert client.post(f"/auth/device/{code['user_code']}/approve").status_code == 200
    minted = client.post("/auth/device/token", json={"device_code": code["device_code"]}).json()

    bearer = {"Authorization": f"Bearer {minted['token']}"}
    assert titles(client.get(NOTES, headers=bearer)) == {"design note"}


def test_approving_a_workspace_the_account_is_not_in_is_a_422(world: dict[str, Any]) -> None:
    client = world["client"]
    code = client.post("/auth/device/code", json={}).json()

    refused = client.post(
        f"/auth/device/{code['user_code']}/approve", json={"workspace_allow": [999999]}
    )

    assert refused.status_code == 422
    assert client.get(f"/auth/device/{code['user_code']}").json()["status"] == "pending"
