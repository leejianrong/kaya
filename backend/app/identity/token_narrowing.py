"""A token's optional narrowing (ADR 0020, KAY-176), shared by every way a token is minted.

One request model, one membership check, and nothing about *enforcement*: that is
``app/auth/authorization.py``'s job and reads ``Principal``. This module only decides what may be
written onto a token row, and the rule is the ADR's: a narrowing can only remove access, so the
caller names workspaces they belong to (anything else is a ``422``, not a silent no-op that would
read as a grant), and a token that would reach nothing at all is refused rather than minted.
"""

import uuid
from typing import Annotated

from fastapi import HTTPException, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.errors import error_body
from app.models.workspace import WorkspaceMember

MAX_ALLOWED_WORKSPACES = 100

WorkspaceId = Annotated[int, Field(ge=1, le=2**31 - 1)]


class TokenNarrowing(BaseModel):
    """``workspace_allow`` absent/``null`` is every workspace the account belongs to; a list limits
    the token to those (an empty list means none). ``allow_personal=false`` hides personal notes."""

    workspace_allow: Annotated[
        list[WorkspaceId] | None, Field(max_length=MAX_ALLOWED_WORKSPACES)
    ] = None
    allow_personal: bool = True

    @model_validator(mode="after")
    def _reaches_something(self) -> "TokenNarrowing":
        if self.workspace_allow is not None:
            self.workspace_allow = sorted(set(self.workspace_allow))
        if self.workspace_allow == [] and not self.allow_personal:
            raise ValueError(
                "a token limited to no workspaces and no personal notes reaches nothing"
            )
        return self


def require_memberships(db: Session, user_id: uuid.UUID, narrowing: TokenNarrowing) -> None:
    """``422 unknown_workspace`` for a workspace id the account is not a member of."""
    if not narrowing.workspace_allow:
        return
    member_of = set(
        db.scalars(
            select(WorkspaceMember.workspace_id).where(
                WorkspaceMember.user_id == user_id,
                WorkspaceMember.workspace_id.in_(narrowing.workspace_allow),
            )
        )
    )
    missing = [w for w in narrowing.workspace_allow if w not in member_of]
    if missing:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            error_body(
                "unknown_workspace",
                "you are not a member of workspace " + ", ".join(str(w) for w in missing),
            ),
        )
