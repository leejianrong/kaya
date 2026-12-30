"""``/api/v1/workspaces`` — workspace CRUD and membership (ADR 0017, KAY-175).

- ``GET    /workspaces``                      — the caller's workspaces, with their role
- ``POST   /workspaces``                      — create one; the caller becomes its first ``owner``
- ``GET    /workspaces/{id}``                 — one workspace (any member)
- ``PATCH  /workspaces/{id}``                 — rename (``MANAGE``)
- ``DELETE /workspaces/{id}``                 — delete (``MANAGE``); ``409`` if it holds notes
- ``GET    /workspaces/{id}/members``         — list members (any member)
- ``POST   /workspaces/{id}/members``         — add by ``user_id`` or ``email`` (``MANAGE``)
- ``PATCH  /workspaces/{id}/members/{user}``  — change a role (``MANAGE``)
- ``DELETE /workspaces/{id}/members/{user}``  — remove (``MANAGE``), or leave (anyone, themselves)
- ``GET    /me``                              — the caller's own account id and email, which is what
  a member needs to name themselves in the leave call above

A non-member gets ``404`` for a workspace, not ``403``: unlike a note ref, a workspace id leaks
nothing the caller may know. A workspace always keeps one ``owner``; demoting or removing the last
is a ``409``. Moving a note between containers is not here.
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import Principal, error_body, get_principal, within_token_allow
from app.auth.authorization import ROLE_ACCESS, Access
from app.db import get_session
from app.identity.models import KayaAccount
from app.models.workspace import (
    MAX_NAME_LEN,
    ROLE_OWNER,
    VALID_ROLES,
    Workspace,
    WorkspaceMember,
)

router = APIRouter(prefix="/api/v1", tags=["workspaces"])

CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
DbSession = Annotated[Session, Depends(get_session)]


class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=MAX_NAME_LEN)


class WorkspaceRead(BaseModel):
    id: int
    name: str
    role: str
    """The caller's own role in it."""
    created_at: datetime
    updated_at: datetime


class MemberRead(BaseModel):
    user_id: uuid.UUID
    email: str
    role: str
    created_at: datetime


class MemberAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: uuid.UUID | None = None
    email: str | None = None
    role: str

    @model_validator(mode="after")
    def _one_identifier(self) -> "MemberAdd":
        if (self.user_id is None) == (self.email is None):
            raise ValueError("give exactly one of user_id or email")
        if self.role not in VALID_ROLES:
            raise ValueError(f"role must be one of {', '.join(VALID_ROLES)}")
        return self


class MemberUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str

    @model_validator(mode="after")
    def _valid_role(self) -> "MemberUpdate":
        if self.role not in VALID_ROLES:
            raise ValueError(f"role must be one of {', '.join(VALID_ROLES)}")
        return self


def _not_found(what: str = "workspace") -> HTTPException:
    return HTTPException(
        status.HTTP_404_NOT_FOUND, error_body(f"{what}_not_found", f"{what} not found")
    )


def _read(workspace: Workspace, role: str) -> WorkspaceRead:
    return WorkspaceRead(
        id=workspace.id,
        name=workspace.name,
        role=role,
        created_at=workspace.created_at,
        updated_at=workspace.updated_at,
    )


def _membership(
    db: Session, principal: Principal, workspace_id: int, require: Access
) -> tuple[Workspace, str]:
    """The workspace and the caller's role, or ``404`` for a non-member and ``403`` for a member
    who lacks ``require``."""
    row = db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(
            Workspace.id == workspace_id,
            WorkspaceMember.user_id == principal.id,
            within_token_allow(principal),
        )
    ).one_or_none()
    if row is None:
        raise _not_found()
    workspace, role = row
    if ROLE_ACCESS.get(role, Access.READ - 1) < require:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            error_body("workspace_forbidden", "this needs the workspace owner role"),
        )
    return workspace, role


def _owner_count(db: Session, workspace_id: int) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(WorkspaceMember)
            .where(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.role == ROLE_OWNER)
        )
        or 0
    )


def _last_owner(code: str) -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT,
        error_body(code, "a workspace must keep at least one owner"),
    )


def _member_read(db: Session, member: WorkspaceMember) -> MemberRead:
    account = db.get(KayaAccount, member.user_id)
    return MemberRead(
        user_id=member.user_id,
        email=account.email if account else "",
        role=member.role,
        created_at=member.created_at,
    )


class MeRead(BaseModel):
    user_id: uuid.UUID
    email: str


@router.get("/me", response_model=MeRead, summary="Who the caller is")
def whoami(principal: CurrentPrincipal) -> MeRead:
    """The account behind the credential. Read-only, any scope; no database access."""
    return MeRead(user_id=principal.id, email=principal.email)


@router.get("/workspaces", response_model=list[WorkspaceRead])
def list_workspaces(db: DbSession, principal: CurrentPrincipal) -> list[WorkspaceRead]:
    rows = db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == principal.id, within_token_allow(principal))
        .order_by(Workspace.id)
    ).all()
    return [_read(workspace, role) for workspace, role in rows]


@router.post("/workspaces", response_model=WorkspaceRead, status_code=status.HTTP_201_CREATED)
def create_workspace(
    payload: WorkspaceCreate, db: DbSession, principal: CurrentPrincipal
) -> WorkspaceRead:
    if principal.workspace_allow is not None:
        # ADR 0020: a workspace made now is outside the token's list, so it could never reach it.
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            error_body(
                "token_not_allowed", "a token limited to some workspaces cannot create a workspace"
            ),
        )
    workspace = Workspace(name=payload.name.strip() or payload.name)
    db.add(workspace)
    db.flush()
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=principal.id, role=ROLE_OWNER))
    db.commit()
    db.refresh(workspace)
    return _read(workspace, ROLE_OWNER)


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceRead)
def read_workspace(workspace_id: int, db: DbSession, principal: CurrentPrincipal) -> WorkspaceRead:
    workspace, role = _membership(db, principal, workspace_id, Access.READ)
    return _read(workspace, role)


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceRead)
def rename_workspace(
    workspace_id: int, payload: WorkspaceCreate, db: DbSession, principal: CurrentPrincipal
) -> WorkspaceRead:
    workspace, role = _membership(db, principal, workspace_id, Access.MANAGE)
    workspace.name = payload.name.strip() or payload.name
    db.commit()
    db.refresh(workspace)
    return _read(workspace, role)


@router.delete("/workspaces/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace(workspace_id: int, db: DbSession, principal: CurrentPrincipal) -> Response:
    workspace, _ = _membership(db, principal, workspace_id, Access.MANAGE)
    try:
        db.delete(workspace)
        db.commit()
    except IntegrityError:
        # `note.workspace_id` is ON DELETE RESTRICT: the database refuses, so no note query here
        # (a note query outside `authorization.py` is what `test_no_unscoped_note_query` forbids).
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            error_body(
                "workspace_not_empty", "a workspace that still holds notes cannot be deleted"
            ),
        ) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/workspaces/{workspace_id}/members", response_model=list[MemberRead])
def list_members(workspace_id: int, db: DbSession, principal: CurrentPrincipal) -> list[MemberRead]:
    _membership(db, principal, workspace_id, Access.READ)
    members = db.scalars(
        select(WorkspaceMember)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(WorkspaceMember.id)
    ).all()
    return [_member_read(db, m) for m in members]


@router.post(
    "/workspaces/{workspace_id}/members",
    response_model=MemberRead,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    workspace_id: int, payload: MemberAdd, db: DbSession, principal: CurrentPrincipal
) -> MemberRead:
    _membership(db, principal, workspace_id, Access.MANAGE)
    if payload.user_id is not None:
        account = db.get(KayaAccount, payload.user_id)
    else:
        assert payload.email is not None
        account = db.scalar(
            select(KayaAccount).where(func.lower(KayaAccount.email) == payload.email.lower())
        )
    if account is None:
        raise _not_found("account")
    member = WorkspaceMember(workspace_id=workspace_id, user_id=account.id, role=payload.role)
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            error_body("already_a_member", "that account is already a member"),
        ) from None
    db.refresh(member)
    return _member_read(db, member)


def _member_row(db: Session, workspace_id: int, user_id: uuid.UUID) -> WorkspaceMember:
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user_id
        )
    )
    if member is None:
        raise _not_found("member")
    return member


@router.patch("/workspaces/{workspace_id}/members/{user_id}", response_model=MemberRead)
def change_member_role(
    workspace_id: int,
    user_id: uuid.UUID,
    payload: MemberUpdate,
    db: DbSession,
    principal: CurrentPrincipal,
) -> MemberRead:
    _membership(db, principal, workspace_id, Access.MANAGE)
    member = _member_row(db, workspace_id, user_id)
    if (
        member.role == ROLE_OWNER
        and payload.role != ROLE_OWNER
        and _owner_count(db, workspace_id) <= 1
    ):
        raise _last_owner("last_owner")
    member.role = payload.role
    db.commit()
    db.refresh(member)
    return _member_read(db, member)


@router.delete(
    "/workspaces/{workspace_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT
)
def remove_member(
    workspace_id: int, user_id: uuid.UUID, db: DbSession, principal: CurrentPrincipal
) -> Response:
    # Anyone may remove themselves (leave); removing someone else needs MANAGE.
    require = Access.READ if user_id == principal.id else Access.MANAGE
    _membership(db, principal, workspace_id, require)
    member = _member_row(db, workspace_id, user_id)
    if member.role == ROLE_OWNER and _owner_count(db, workspace_id) <= 1:
        raise _last_owner("last_owner")
    db.delete(member)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
