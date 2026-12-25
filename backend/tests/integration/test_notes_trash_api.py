"""The notes trash (KAY-139, ADR 0015 precondition 2): soft delete, list, restore, purge.

Fixtures are copied from ``test_notes_api.py`` (``tests/`` is not a package). **No ``import app.*``
at module top** - see the package docstring.
"""

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from tests.integration.auth_helpers import override_get_principal, seed_kaya_account

BACKEND_ROOT = Path(__file__).resolve().parents[2]

ALICE_TOKEN = "a-caller-supplied-string-kaya-does-not-parse"
BOB_TOKEN = "a-different-caller-supplied-string"
ALICE_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
BOB_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")

NOTES = "/api/v1/notes"


def _alembic_config() -> Any:
    from alembic.config import Config

    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return config


@pytest.fixture
def known_principals() -> dict[str, Any]:
    return {}


@pytest.fixture
def client(database_url: str, known_principals: dict[str, Any]) -> Iterator[Any]:
    """The **real** app — ``app.main.app``, router and error handlers — with only "who is calling"
    faked (``auth_helpers.override_get_principal``)."""
    from alembic import command
    from fastapi.testclient import TestClient

    from app.db import get_sessionmaker
    from app.main import app

    command.upgrade(_alembic_config(), "head")

    def empty() -> None:
        with get_sessionmaker()() as session:
            session.execute(text("TRUNCATE TABLE note, kaya_account CASCADE"))
            session.commit()

    empty()
    override_get_principal(app, known_principals)
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        empty()


@pytest.fixture
def alice(client: Any, known_principals: dict[str, Any]) -> Any:
    """Depends on ``client`` — not for the client itself, but so its ``empty()`` truncation has
    already run before this inserts a row: `known_principals` alone races the fixture order,
    `kaya_account` does not, and this is the one fixture that can't afford to lose."""
    from app.auth.principal import Principal
    from app.db import get_sessionmaker

    with get_sessionmaker()() as session:
        seed_kaya_account(session, id=ALICE_ID, email="alice@example.com")

    principal = Principal(id=ALICE_ID, email="alice@example.com")
    known_principals[ALICE_TOKEN] = principal
    return principal


@pytest.fixture
def bob(client: Any, known_principals: dict[str, Any]) -> Any:
    from app.auth.principal import Principal
    from app.db import get_sessionmaker

    with get_sessionmaker()() as session:
        seed_kaya_account(session, id=BOB_ID, email="bob@example.com")

    principal = Principal(id=BOB_ID, email="bob@example.com")
    known_principals[BOB_TOKEN] = principal
    return principal


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create(client: Any, token: str, **fields: str) -> dict[str, Any]:
    fields.setdefault("title", "a note")
    response = client.post(NOTES, json=fields, headers=auth(token))
    assert response.status_code == 201, response.text
    return response.json()


def trash(client: Any, ref: str, token: str = ALICE_TOKEN) -> Any:
    return client.delete(f"{NOTES}/{ref}", headers=auth(token))


def listed(client: Any, token: str = ALICE_TOKEN, **params: Any) -> list[str]:
    response = client.get(NOTES, params=params, headers=auth(token))
    return [n["ref"] for n in response.json()["notes"]]


def in_trash(client: Any, token: str = ALICE_TOKEN, **params: Any) -> list[dict[str, Any]]:
    response = client.get(f"{NOTES}/trash", params=params, headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()["notes"]


@pytest.mark.usefixtures("alice")
def test_delete_moves_a_note_to_the_trash_and_hides_it_everywhere(client: Any) -> None:
    note = create(client, ALICE_TOKEN, title="runbook", body="restart the pods")
    ref = note["ref"]

    assert trash(client, ref).status_code == 204

    assert listed(client) == []
    assert listed(client, q="runbook") == []
    for method, path in (
        ("get", f"{NOTES}/{ref}"),
        ("get", f"{NOTES}/{ref}/versions"),
        ("get", f"{NOTES}/{ref}/backlinks"),
        ("patch", f"{NOTES}/{ref}"),
        ("delete", f"{NOTES}/{ref}"),
    ):
        body = {"json": {"title": "x"}} if method == "patch" else {}
        response = getattr(client, method)(path, headers=auth(ALICE_TOKEN), **body)
        assert response.status_code == 404, (method, path)
    entry = in_trash(client)[0]
    assert entry["ref"] == ref and entry["deleted_at"]


@pytest.mark.usefixtures("alice")
def test_restore_returns_the_note_unchanged_with_its_ref_and_versions(client: Any) -> None:
    note = create(client, ALICE_TOKEN, title="runbook", body="v1")
    client.patch(f"{NOTES}/{note['ref']}", json={"body": "v2"}, headers=auth(ALICE_TOKEN))
    before = client.get(f"{NOTES}/{note['ref']}", headers=auth(ALICE_TOKEN)).json()
    versions = client.get(f"{NOTES}/{note['ref']}/versions", headers=auth(ALICE_TOKEN)).json()
    trash(client, note["ref"])

    response = client.post(f"{NOTES}/{note['ref']}/restore", headers=auth(ALICE_TOKEN))

    assert response.status_code == 200
    assert response.json() == before, "ref, id, body and updated_at all survive the round trip"
    assert listed(client) == [note["ref"]]
    assert in_trash(client) == []
    after = client.get(f"{NOTES}/{note['ref']}/versions", headers=auth(ALICE_TOKEN)).json()
    assert after == versions


@pytest.mark.usefixtures("alice")
def test_restore_and_purge_of_a_live_note_are_a_409(client: Any) -> None:
    ref = create(client, ALICE_TOKEN)["ref"]

    for response in (
        client.post(f"{NOTES}/{ref}/restore", headers=auth(ALICE_TOKEN)),
        client.delete(f"{NOTES}/{ref}/purge", headers=auth(ALICE_TOKEN)),
    ):
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "note_not_in_trash"
    assert listed(client) == [ref]


@pytest.mark.usefixtures("alice")
def test_purge_is_explicit_and_final_and_the_ref_is_never_reused(client: Any) -> None:
    ref = create(client, ALICE_TOKEN)["ref"]
    trash(client, ref)

    assert client.delete(f"{NOTES}/{ref}/purge", headers=auth(ALICE_TOKEN)).status_code == 204

    assert in_trash(client) == []
    assert client.post(f"{NOTES}/{ref}/restore", headers=auth(ALICE_TOKEN)).status_code == 404
    assert create(client, ALICE_TOKEN)["ref"] != ref


@pytest.mark.usefixtures("alice", "bob")
def test_the_trash_is_the_callers_own(client: Any) -> None:
    ref = create(client, ALICE_TOKEN)["ref"]
    trash(client, ref)

    assert in_trash(client, BOB_TOKEN) == []
    # The same `403` a live note of somebody else's gets (`authorize_note`): trash adds no new leak.
    assert client.post(f"{NOTES}/{ref}/restore", headers=auth(BOB_TOKEN)).status_code == 403
    assert client.delete(f"{NOTES}/{ref}/purge", headers=auth(BOB_TOKEN)).status_code == 403
    assert len(in_trash(client)) == 1


@pytest.mark.usefixtures("alice")
def test_the_trash_lists_newest_deleted_first_and_pages(client: Any) -> None:
    refs = [create(client, ALICE_TOKEN, title=f"n{i}")["ref"] for i in range(3)]
    for ref in refs:
        trash(client, ref)

    first = client.get(f"{NOTES}/trash", params={"limit": 2}, headers=auth(ALICE_TOKEN)).json()
    second = client.get(
        f"{NOTES}/trash",
        params={"limit": 2, "cursor": first["next_cursor"]},
        headers=auth(ALICE_TOKEN),
    ).json()

    walked = [n["ref"] for n in first["notes"] + second["notes"]]
    assert walked == list(reversed(refs))
    assert second["next_cursor"] is None


@pytest.mark.usefixtures("alice")
def test_a_list_cursor_is_not_a_trash_cursor(client: Any) -> None:
    for index in range(3):
        create(client, ALICE_TOKEN, title=f"n{index}")
    cursor = client.get(NOTES, params={"limit": 1}, headers=auth(ALICE_TOKEN)).json()["next_cursor"]

    response = client.get(f"{NOTES}/trash", params={"cursor": cursor}, headers=auth(ALICE_TOKEN))

    assert response.status_code == 400


def links(client: Any, ref: str) -> list[dict[str, Any]]:
    response = client.get(f"{NOTES}/{ref}/links", headers=auth(ALICE_TOKEN))
    assert response.status_code == 200, response.text
    return response.json()["links"]


@pytest.mark.usefixtures("alice")
def test_backlinks_and_graph_ignore_trashed_notes_and_restore_brings_them_back(
    client: Any,
) -> None:
    target = create(client, ALICE_TOKEN, title="target")
    source = create(client, ALICE_TOKEN, title="source", body="see [[target]]")

    def backlinks() -> list[str]:
        response = client.get(f"{NOTES}/{target['ref']}/backlinks", headers=auth(ALICE_TOKEN))
        return [n["ref"] for n in response.json()["notes"]]

    def graph() -> dict[str, Any]:
        return client.get("/api/v1/graph", headers=auth(ALICE_TOKEN)).json()

    assert backlinks() == [source["ref"]]
    assert len(graph()["edges"]) == 1

    trash(client, source["ref"])
    assert backlinks() == []
    assert [n["ref"] for n in graph()["nodes"]] == [target["ref"]]
    assert graph()["edges"] == []

    client.post(f"{NOTES}/{source['ref']}/restore", headers=auth(ALICE_TOKEN))
    assert backlinks() == [source["ref"]]

    trash(client, target["ref"])
    assert graph()["edges"] == []
    assert links(client, source["ref"])[0]["resolved_ref"] is None, "a trashed target is unresolved"

    client.post(f"{NOTES}/{target['ref']}/restore", headers=auth(ALICE_TOKEN))
    assert links(client, source["ref"])[0]["resolved_ref"] == target["ref"]
    assert len(graph()["edges"]) == 1


@pytest.mark.usefixtures("alice")
def test_a_title_link_does_not_resolve_to_a_trashed_note_until_it_is_restored(
    client: Any,
) -> None:
    target = create(client, ALICE_TOKEN, title="target")
    trash(client, target["ref"])
    source = create(client, ALICE_TOKEN, title="source", body="see [[target]]")

    assert links(client, source["ref"])[0]["resolved_ref"] is None

    client.post(f"{NOTES}/{target['ref']}/restore", headers=auth(ALICE_TOKEN))

    assert links(client, source["ref"])[0]["resolved_ref"] == target["ref"]


@pytest.mark.usefixtures("alice")
def test_a_folder_move_leaves_a_trashed_note_where_it_was(client: Any) -> None:
    kept = create(client, ALICE_TOKEN, title="kept", path="old/kept.md")
    gone = create(client, ALICE_TOKEN, title="gone", path="old/gone.md")
    trash(client, gone["ref"])

    moved = client.post(
        f"{NOTES}/move-folder", json={"from": "old", "to": "new"}, headers=auth(ALICE_TOKEN)
    )
    assert moved.status_code == 200, moved.text

    restored = client.post(f"{NOTES}/{gone['ref']}/restore", headers=auth(ALICE_TOKEN)).json()
    assert restored["path"] == "old/gone.md"
    assert client.get(f"{NOTES}/{kept['ref']}", headers=auth(ALICE_TOKEN)).json()["path"] == (
        "new/kept.md"
    )
