"""``GET /api/v1/notes`` paging (KAY-140, ADR 0015 precondition 3): a keyset cursor, end to end.

Fixtures are copied from ``test_notes_api.py`` rather than imported (``tests/`` is not a package).
**No ``import app.*`` at module top** - see the package docstring.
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


def walk(client: Any, params: dict[str, Any]) -> list[list[str]]:
    """Follow ``next_cursor`` to the end; one list of refs per page."""
    pages: list[list[str]] = []
    cursor = None
    while True:
        query = dict(params, **({"cursor": cursor} if cursor else {}))
        body = client.get(NOTES, params=query, headers=auth(ALICE_TOKEN)).json()
        pages.append([n["ref"] for n in body["notes"]])
        cursor = body["next_cursor"]
        if cursor is None:
            return pages


@pytest.mark.usefixtures("alice")
def test_a_default_page_is_fifty_and_carries_a_cursor(client: Any) -> None:
    for index in range(53):
        create(client, ALICE_TOKEN, title=f"note {index}")

    response = client.get(NOTES, headers=auth(ALICE_TOKEN))
    body = response.json()

    assert len(body["notes"]) == 50
    assert body["next_cursor"]
    assert response.headers["X-Next-Cursor"] == body["next_cursor"]


@pytest.mark.usefixtures("alice")
def test_the_last_page_has_no_cursor(client: Any) -> None:
    create(client, ALICE_TOKEN)

    response = client.get(NOTES, headers=auth(ALICE_TOKEN))

    assert response.json()["next_cursor"] is None
    assert "X-Next-Cursor" not in response.headers


@pytest.mark.usefixtures("alice")
def test_walking_the_cursor_yields_every_note_once_in_list_order(client: Any) -> None:
    for index in range(23):
        create(client, ALICE_TOKEN, title=f"note {index}")
    everything = [
        n["ref"]
        for n in client.get(NOTES, params={"limit": 200}, headers=auth(ALICE_TOKEN)).json()["notes"]
    ]

    pages = walk(client, {"limit": 10})

    assert [len(page) for page in pages] == [10, 10, 3]
    assert [ref for page in pages for ref in page] == everything
    assert len(set(everything)) == 23


@pytest.mark.usefixtures("alice")
def test_a_cursor_round_trips_with_a_search_term(client: Any) -> None:
    for index in range(7):
        create(client, ALICE_TOKEN, title=f"reading list {index}", body="reading " * (index % 3))
    create(client, ALICE_TOKEN, title="unrelated")
    everything = client.get(
        NOTES, params={"q": "reading", "limit": 200}, headers=auth(ALICE_TOKEN)
    ).json()["notes"]

    pages = walk(client, {"q": "reading", "limit": 3})

    assert [ref for page in pages for ref in page] == [n["ref"] for n in everything]
    assert len(everything) == 7


@pytest.mark.usefixtures("alice")
def test_a_cursor_cannot_be_replayed_under_another_search(client: Any) -> None:
    for index in range(4):
        create(client, ALICE_TOKEN, title=f"reading {index}")
    cursor = client.get(
        NOTES, params={"q": "reading", "limit": 2}, headers=auth(ALICE_TOKEN)
    ).json()["next_cursor"]

    for params in ({"cursor": cursor}, {"cursor": cursor, "q": "other"}):
        response = client.get(NOTES, params=params, headers=auth(ALICE_TOKEN))
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "invalid_cursor"


@pytest.mark.usefixtures("alice")
def test_a_garbled_cursor_is_a_400(client: Any) -> None:
    response = client.get(NOTES, params={"cursor": "not-a-cursor"}, headers=auth(ALICE_TOKEN))

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_cursor"


@pytest.mark.usefixtures("alice")
@pytest.mark.parametrize("limit", ["0", "201", "-1", "x"])
def test_a_limit_outside_1_to_200_is_a_422(client: Any, limit: str) -> None:
    response = client.get(NOTES, params={"limit": limit}, headers=auth(ALICE_TOKEN))

    assert response.status_code == 422


@pytest.mark.usefixtures("alice", "bob")
def test_a_page_never_includes_another_callers_notes(client: Any) -> None:
    create(client, BOB_TOKEN, title="bob's")
    for index in range(3):
        create(client, ALICE_TOKEN, title=f"alice {index}")

    pages = walk(client, {"limit": 2})

    assert sum(len(page) for page in pages) == 3


@pytest.mark.usefixtures("alice")
def test_a_large_corpus_pages_without_loss(client: Any, known_principals: dict[str, Any]) -> None:
    from app.db import get_sessionmaker

    with get_sessionmaker()() as session:
        session.execute(
            text(
                "INSERT INTO note (title, body, path, owner_id) "
                "SELECT 'bulk ' || g, 'text', '', :owner FROM generate_series(1, 1200) g"
            ),
            {"owner": str(ALICE_ID)},
        )
        session.commit()

    pages = walk(client, {"limit": 200})

    refs = [ref for page in pages for ref in page]
    assert len(pages) == 6
    assert len(refs) == len(set(refs)) == 1200
