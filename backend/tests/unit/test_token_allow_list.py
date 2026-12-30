"""A token's allow-list, decided without a database (ADR 0020, KAY-176)."""

import uuid

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.auth.authorization import (
    Access,
    note_access,
    notes_visible_to,
    require_personal_space,
    workspace_role_of,
    writable_workspace_ids,
)
from app.auth.principal import Principal
from app.identity.token_narrowing import TokenNarrowing
from app.models import Note

ME = uuid.uuid4()


def principal(**narrowing: object) -> Principal:
    return Principal(id=ME, email="me@example.com", **narrowing)  # type: ignore[arg-type]


def sql(statement: object) -> str:
    return str(
        statement.compile(  # type: ignore[attr-defined]
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )


def test_an_unnarrowed_principal_is_not_narrowed() -> None:
    assert not principal().narrowed
    assert principal(workspace_allow=frozenset()).narrowed
    assert principal(allow_personal=False).narrowed


def test_a_personal_note_is_refused_to_a_token_that_dropped_personal() -> None:
    note = Note(owner_id=ME, workspace_id=None)

    assert note_access(principal(), note, None) is Access.MANAGE
    assert note_access(principal(allow_personal=False), note, None) is None


def test_the_list_query_carries_the_allow_list_and_the_personal_switch() -> None:
    plain = sql(notes_visible_to(principal()))
    listed = sql(notes_visible_to(principal(workspace_allow=frozenset({7, 9}))))
    no_personal = sql(notes_visible_to(principal(allow_personal=False)))

    assert "workspace_member.workspace_id IN (7, 9)" in listed
    assert "workspace_member.workspace_id IN" not in plain
    assert "workspace_id IS NULL" in plain
    assert "workspace_id IS NULL" not in no_personal


def test_an_empty_allow_list_reaches_no_workspace() -> None:
    assert "1 != 1" in sql(notes_visible_to(principal(workspace_allow=frozenset())))


def test_role_and_write_lookups_are_cut_by_the_allow_list() -> None:
    narrowed = principal(workspace_allow=frozenset({7}))

    assert "workspace_member.workspace_id IN (7)" in sql(workspace_role_of(narrowed, 9))
    assert "workspace_member.workspace_id IN (7)" in sql(writable_workspace_ids(narrowed))


def test_require_personal_space_is_a_403() -> None:
    require_personal_space(principal())
    with pytest.raises(HTTPException) as refused:
        require_personal_space(principal(allow_personal=False))

    assert refused.value.status_code == 403
    assert refused.value.detail["error"]["code"] == "token_not_allowed"


def test_a_narrowing_is_deduplicated_and_sorted() -> None:
    assert TokenNarrowing(workspace_allow=[9, 3, 9]).workspace_allow == [3, 9]


def test_a_narrowing_that_reaches_nothing_is_invalid() -> None:
    with pytest.raises(ValidationError):
        TokenNarrowing(workspace_allow=[], allow_personal=False)
    TokenNarrowing(workspace_allow=[], allow_personal=True)
    TokenNarrowing(workspace_allow=None, allow_personal=False)


@pytest.mark.parametrize("bad", [0, -1, 2**31])
def test_a_workspace_id_must_be_a_real_id(bad: int) -> None:
    with pytest.raises(ValidationError):
        TokenNarrowing(workspace_allow=[bad])
