"""``?workspace_id=`` on the note lists, the trash and the graph (KAY-175).

Absent means today's behaviour: every note the caller may read, personal and every workspace. A
number narrows to that workspace and ``personal`` to the caller's personal space; anything else is
``400 invalid_workspace_filter``. A workspace the caller is not a member of is ``404
workspace_not_found``, the same answer ``/workspaces/{id}`` gives (a workspace id leaks nothing),
whether it exists or not.

The clause only narrows: ``notes_visible_to`` stays the one place scoping is decided.
``tag`` is what a keyset cursor is bound to, so a cursor minted under one filter is a
``400 invalid_cursor`` under another, as it is for ``q``.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Query, status
from sqlalchemy import ColumnElement
from sqlalchemy.orm import Session

from app.auth import Principal, error_body, get_principal, in_workspace, workspace_role_of
from app.db import get_session

PERSONAL = "personal"


@dataclass(frozen=True)
class ContainerFilter:
    clause: ColumnElement[bool] | None = None
    tag: str = ""

    def scope(self, base: str) -> str:
        """The cursor scope: ``base`` alone when unfiltered, so old cursors stay valid."""
        return f"{base}:{self.tag}" if self.tag else base


def _no_such_workspace() -> HTTPException:
    return HTTPException(
        status.HTTP_404_NOT_FOUND, error_body("workspace_not_found", "workspace not found")
    )


def container_filter(
    principal: Annotated[Principal, Depends(get_principal)],
    session: Annotated[Session, Depends(get_session)],
    workspace_id: Annotated[
        str | None,
        Query(
            description="A workspace id, or `personal` for the personal space. "
            "Omit for every note you can read."
        ),
    ] = None,
) -> ContainerFilter:
    if workspace_id is None:
        return ContainerFilter()
    if workspace_id == PERSONAL:
        if not principal.allow_personal:
            raise _no_such_workspace()
        return ContainerFilter(in_workspace(None), PERSONAL)
    if not (workspace_id.isascii() and workspace_id.isdigit()) or int(workspace_id) > 2**31 - 1:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            error_body(
                "invalid_workspace_filter",
                "workspace_id must be a workspace id or 'personal'",
            ),
        )
    wanted = int(workspace_id)
    if session.scalar(workspace_role_of(principal, wanted)) is None:
        raise _no_such_workspace()
    return ContainerFilter(in_workspace(wanted), str(wanted))


ContainerScope = Annotated[ContainerFilter, Depends(container_filter)]
