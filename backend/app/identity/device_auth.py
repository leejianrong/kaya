"""RFC 8628 Device Authorization Grant endpoints (ADR 0013, KAN-1743) — **and**, since ADR 0014
(KAN-1744), the token endpoint the authorization_code+PKCE grant shares with it.

Five routes, mounted at `/auth/device` — unversioned, like the rest of `/auth/*`
(`app/identity/router.py`'s own reasoning: authentication infrastructure, not a versioned API
resource):

- `POST /auth/device/code` — no auth. `kaya auth login` calls this first.
- `POST /auth/device/token` — no auth. The **one** `token_endpoint` every grant kaya issues shares
  (`app/identity/oauth_server_metadata.py`): RFC 8628 device-code polling (unchanged since ADR
  0013) and, since ADR 0014, `grant_type=authorization_code` — see `_exchange_authorization_code`.
- `GET /auth/device/{user_code}` — **cookie-session auth required.** The consent screen's own read.
- `POST /auth/device/{user_code}/approve` — cookie-session auth required.
- `POST /auth/device/{user_code}/deny` — cookie-session auth required.

**Two error shapes in one router, and that split is deliberate, not an inconsistency.** `code`/
`token` speak RFC 8628 §3.5's own wire format — `{"error": "<code>"}`, a flat string a spec-aware
device-flow client reads by field name — because they are OAuth protocol surface, not kaya's REST
API surface; the CLI (`kaya_client.device_login`) is written against that spec, not against
`{"error": {"code","message"}}`. This is the same exception kaya's own `fastapi-users`-mounted
`/auth/login` already takes for the identical reason (third-party OAuth wire format, not this
codebase's own convention) — see `app/identity/router.py`. The three consent routes are ordinary,
kaya-owned, cookie-authenticated JSON endpoints exactly like `/api/v1/tokens`, so they use kaya's
own `error_body` shape like everything else under `app/api/`.

**Gated on `get_current_active_user`, not `get_principal`.** The same chicken-and-egg reasoning
`app/api/tokens.py` gives for minting kaya's very first PAT: approving a device-flow login mints a
token, so the approver must be a real, logged-in-via-GitHub human — never a `kaya_pat_…` bearer,
which `get_principal` would also accept.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

# From the submodule, not `app.auth` itself: `app.auth`'s own import chain reaches
# `app.identity.models` (via `kaya_principal.py`), so importing this package from `app.auth`'s
# `__init__` would be circular. `errors.py` has no dependency of its own, so this is safe.
from app.auth.errors import error_body
from app.config import get_settings
from app.db import get_session
from app.identity.current_user import get_current_active_user
from app.identity.device_flow import (
    DEVICE_CODE_TTL_SECONDS,
    DEVICE_POLL_INTERVAL_SECONDS,
    STATUS_APPROVED,
    STATUS_DENIED,
    STATUS_PENDING,
    DeviceAuthorization,
    generate_device_code,
    generate_user_code,
    poll_throttle,
)
from app.identity.device_flow_schemas import (
    DeviceApprove,
    DeviceAuthorizationRead,
    DeviceCodeRequest,
    DeviceCodeResponse,
)
from app.identity.models import KayaAccount
from app.identity.oauth_authorize import canonical_mcp_resource, verify_pkce
from app.identity.oauth_client import resolve_client
from app.identity.pat import PersonalAccessToken, generate_token, hash_token
from app.identity.pat_schemas import DeviceTokenCreated
from app.identity.refresh_token import (
    ACCESS_TOKEN_TTL_SECONDS,
    DEVICE_FLOW_CLIENT_ID,
    REFRESH_TOKEN_TTL_SECONDS,
    OAuthRefreshToken,
    generate_refresh_token,
)
from app.identity.token_narrowing import require_memberships

router = APIRouter(prefix="/auth/device", tags=["identity"])

CurrentUser = Annotated[KayaAccount, Depends(get_current_active_user)]
DbSession = Annotated[Session, Depends(get_session)]

_USER_CODE_COLLISION_RETRIES = 5
"""Retry budget for the astronomically unlikely `user_code` collision (~26 bits of entropy over an
ever-growing but short-lived population) before surfacing a `500` rather than looping forever."""

DEVICE_CODE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
"""RFC 8628's registered `grant_type` identifier. `kaya auth login` (KAN-1743) predates this
endpoint serving a second grant and never sends `grant_type` at all — an absent value defaults to
this one (`poll_device_token`), the same backward compatibility pandan's own build accepted."""


def _oauth_error(error: str) -> JSONResponse:
    """RFC 8628 §3.5's error body. Always `400` — the spec uses the token endpoint's ordinary
    error status for every one of these. See the module docstring for why this is not
    `error_body`."""
    return JSONResponse(status_code=400, content={"error": error})


@router.post("/code", response_model=DeviceCodeResponse)
def create_device_code(
    payload: DeviceCodeRequest, request: Request, db: DbSession
) -> DeviceCodeResponse:
    """Start a device-flow login. No auth — this is the entry point for a CLI with no credential."""
    secret = get_settings().kaya_auth_secret
    # The CLI has no cookie session yet, so its request cannot be checked against memberships here;
    # it is only a pre-selection, and approval re-checks whatever is finally chosen.
    device_code = generate_device_code()
    expires_at = datetime.now(UTC) + timedelta(seconds=DEVICE_CODE_TTL_SECONDS)

    for attempt in range(_USER_CODE_COLLISION_RETRIES):
        row = DeviceAuthorization(
            device_code_hash=hash_token(device_code, secret),
            user_code=generate_user_code(),
            requested_scope=payload.scope.value,
            workspace_allow=payload.workspace_allow,
            allow_personal=payload.allow_personal,
            expires_at=expires_at,
        )
        db.add(row)
        try:
            db.commit()
            break
        except IntegrityError:
            db.rollback()
            if attempt == _USER_CODE_COLLISION_RETRIES - 1:
                raise
    db.refresh(row)

    verification_uri = f"{str(request.base_url).rstrip('/')}/device"
    return DeviceCodeResponse(
        device_code=device_code,
        user_code=row.user_code,
        verification_uri=verification_uri,
        verification_uri_complete=f"{verification_uri}?user_code={row.user_code}",
        expires_in=DEVICE_CODE_TTL_SECONDS,
        interval=DEVICE_POLL_INTERVAL_SECONDS,
    )


async def _parse_token_request_body(request: Request) -> dict:
    """Real OAuth clients (Claude.ai, ChatGPT, Cursor) POST RFC 6749 §4.1.3
    `application/x-www-form-urlencoded` bodies for `authorization_code` — kaya's own CLI sends
    JSON instead (KAN-1743, an accepted deviation since it was the only device-flow client at the
    time). This endpoint is the one `token_endpoint` every grant shares
    (`app/identity/oauth_server_metadata.py`), so it accepts either wire format rather than forcing
    every caller onto the CLI's own JSON convention."""
    content_type = request.headers.get("content-type", "")
    if "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        return {k: str(v) for k, v in form.items()}
    try:
        body = await request.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _mint_access_token(
    db: Session,
    *,
    user_id: Any,
    name: str,
    scope: str,
    client_id: str,
    workspace_allow: list[int] | None,
    allow_personal: bool,
) -> tuple[str, PersonalAccessToken, str]:
    """A short-lived access token and its paired refresh token (ADR 0016, KAY-171) → `(raw access
    token, its row, raw refresh token)`. Shared by all three grants so they cannot drift apart.

    Flushes, never commits: the caller stamps the row it is redeeming (`redeemed_at`/`consumed_at`)
    and commits once, so a redeemed code can never exist without the token it paid for, nor the
    reverse. The access token is an ordinary `personal_access_token`, so `get_principal` needed no
    change; only `expires_at` makes it short-lived. The narrowing (ADR 0020) is passed on
    explicitly, so a refresh cannot forget to carry it over."""
    secret = get_settings().kaya_auth_secret
    now = datetime.now(UTC)
    raw, prefix, token_hash = generate_token(secret)
    pat = PersonalAccessToken(
        user_id=user_id,
        name=name,
        token_hash=token_hash,
        token_prefix=prefix,
        scope=scope,
        workspace_allow=workspace_allow,
        allow_personal=allow_personal,
        expires_at=now + timedelta(seconds=ACCESS_TOKEN_TTL_SECONDS),
    )
    db.add(pat)
    db.flush()  # assigns pat.id, which the refresh row's foreign key needs

    refresh_raw, refresh_hash = generate_refresh_token(secret)
    db.add(
        OAuthRefreshToken(
            token_hash=refresh_hash,
            personal_access_token_id=pat.id,
            client_id=client_id,
            expires_at=now + timedelta(seconds=REFRESH_TOKEN_TTL_SECONDS),
        )
    )
    return raw, pat, refresh_raw


def _exchange_authorization_code(body: dict, request: Request, db: Session) -> JSONResponse | dict:
    """`grant_type=authorization_code` (ADR 0014, KAN-1744) — redeem the code
    `POST /auth/authorize/approve` minted. Response shape is RFC 6749 §5.1 verbatim
    (`access_token`/`token_type`/...), unlike the device-code branch's CLI-specific shape below —
    this branch's caller is a real third-party OAuth client, not kaya's own CLI.

    **The token is short-lived and comes with a refresh token** (ADR 0016, which reversed ADR 0014's
    original "no refresh-token rotation"): one hour, then `_exchange_refresh_token`.
    """
    secret = get_settings().kaya_auth_secret
    code = body.get("code")
    redirect_uri = body.get("redirect_uri")
    client_id = body.get("client_id")
    code_verifier = body.get("code_verifier")
    resource = body.get("resource")
    if not all([code, redirect_uri, client_id, code_verifier, resource]):
        return _oauth_error("invalid_request")

    row = db.scalars(
        select(DeviceAuthorization).where(DeviceAuthorization.code_hash == hash_token(code, secret))
    ).first()
    # Every "not a live, redeemable row" case collapses to `invalid_grant`, uniformly — same
    # "don't turn a lookup into an oracle" convention the device-code branch above follows for
    # `expired_token`.
    if row is None or row.expires_at <= datetime.now(UTC) or row.redeemed_at is not None:
        return _oauth_error("invalid_grant")
    if row.client_id != client_id or row.redirect_uri != redirect_uri or row.resource != resource:
        return _oauth_error("invalid_grant")
    if row.resource != canonical_mcp_resource(request):
        return _oauth_error("invalid_grant")
    if not verify_pkce(code_verifier, row.code_challenge or ""):
        return _oauth_error("invalid_grant")

    client_name = None
    resolved = resolve_client(db, client_id)
    if resolved is not None:
        client_name = resolved.client_name

    raw, pat, refresh_raw = _mint_access_token(
        db,
        user_id=row.user_id,
        name=f"{client_name or 'OAuth client'} (authorization code)",
        scope=row.requested_scope,
        client_id=client_id,
        workspace_allow=row.workspace_allow,
        allow_personal=row.allow_personal,
    )
    row.pat_id = pat.id
    row.redeemed_at = datetime.now(UTC)
    db.commit()

    return {
        "access_token": raw,
        "token_type": "Bearer",
        "expires_in": ACCESS_TOKEN_TTL_SECONDS,
        "refresh_token": refresh_raw,
        "scope": pat.scope,
    }


def _exchange_refresh_token(body: dict, db: Session) -> JSONResponse | dict:
    """`grant_type=refresh_token` (ADR 0016, KAY-171): rotate. Consumes the presented refresh token,
    mints a fresh access token and a fresh refresh token carrying over the old one's scope, and
    answers in RFC 6749 §5.1's flat shape (the same one `authorization_code` uses).

    Every "not a live, redeemable row" case collapses to `invalid_grant`, uniformly, so this is not
    an oracle for which tokens ever existed. A consumed token is `invalid_grant` too, which is the
    single-use property; reuse does not revoke the rest of the family (ADR 0016 defers that).

    The superseded access token is deleted **when it has already expired**, which is the normal case
    (a client refreshes because it got a `401`). Left in place, an hourly refresh would add 24 dead
    rows a day to the Tokens page. An access token that has *not* yet expired is left to expire on
    its own, so a request still in flight on it is not cut off. Deleting the access token cascades
    to the consumed refresh row, after which that token is `invalid_grant` for want of a row, the
    same answer as before."""
    secret = get_settings().kaya_auth_secret
    refresh_token = body.get("refresh_token")
    client_id = body.get("client_id")
    if not refresh_token or not client_id:
        return _oauth_error("invalid_request")

    row = db.scalars(
        select(OAuthRefreshToken).where(
            OAuthRefreshToken.token_hash == hash_token(refresh_token, secret)
        )
    ).first()
    now = datetime.now(UTC)
    if row is None or row.expires_at <= now or row.consumed_at is not None:
        return _oauth_error("invalid_grant")
    if row.client_id != client_id:
        return _oauth_error("invalid_grant")

    old_pat = db.get(PersonalAccessToken, row.personal_access_token_id)
    if old_pat is None:
        return _oauth_error("invalid_grant")

    raw, pat, refresh_raw = _mint_access_token(
        db,
        user_id=old_pat.user_id,
        name=old_pat.name,
        scope=old_pat.scope,
        client_id=client_id,
        workspace_allow=old_pat.workspace_allow,
        allow_personal=old_pat.allow_personal,
    )
    row.consumed_at = now
    if old_pat.expires_at is not None and old_pat.expires_at <= now:
        db.delete(old_pat)
    db.commit()

    return {
        "access_token": raw,
        "token_type": "Bearer",
        "expires_in": ACCESS_TOKEN_TTL_SECONDS,
        "refresh_token": refresh_raw,
        "scope": pat.scope,
    }


@router.post("/token")
async def poll_device_token(request: Request, db: DbSession):
    """The one `token_endpoint` every grant kaya issues shares
    (`app/identity/oauth_server_metadata.py`): RFC 8628 device-code polling (below, unchanged since
    ADR 0013) plus the `authorization_code` grant ADR 0014 adds (KAN-1744, delegated to
    `_exchange_authorization_code`)."""
    body = await _parse_token_request_body(request)
    grant_type = body.get("grant_type") or DEVICE_CODE_GRANT
    if grant_type == "authorization_code":
        return _exchange_authorization_code(body, request, db)
    if grant_type == "refresh_token":
        return _exchange_refresh_token(body, db)
    if grant_type != DEVICE_CODE_GRANT:
        return _oauth_error("unsupported_grant_type")

    device_code = body.get("device_code")
    if not device_code:
        return _oauth_error("invalid_request")

    # RFC 8628 device-code polling, unchanged since ADR 0013. Every "not a live, pending row" case
    # (unknown code, expired, already redeemed) collapses to the same `expired_token` response,
    # uniformly — a stale poll must not be usable to probe whether a code ever existed.
    secret = get_settings().kaya_auth_secret
    row = db.scalars(
        select(DeviceAuthorization).where(
            DeviceAuthorization.device_code_hash == hash_token(device_code, secret)
        )
    ).first()
    if row is None:
        return _oauth_error("expired_token")
    if row.expires_at <= datetime.now(UTC) or row.redeemed_at is not None:
        poll_throttle.forget(row.device_code_hash)
        return _oauth_error("expired_token")
    if poll_throttle.too_soon(row.device_code_hash):
        return _oauth_error("slow_down")
    if row.status == STATUS_DENIED:
        poll_throttle.forget(row.device_code_hash)
        return _oauth_error("access_denied")
    if row.status == STATUS_PENDING:
        return _oauth_error("authorization_pending")

    # status == "approved": mint the PAT now, on this first successful poll — see
    # `DeviceAuthorization`'s own docstring for why minting happens here and not at approval.
    raw, pat, refresh_raw = _mint_access_token(
        db,
        user_id=row.user_id,
        name="Device flow login",
        scope=row.requested_scope,
        client_id=DEVICE_FLOW_CLIENT_ID,
        workspace_allow=row.workspace_allow,
        allow_personal=row.allow_personal,
    )
    row.pat_id = pat.id
    row.redeemed_at = datetime.now(UTC)
    db.commit()
    db.refresh(pat)
    poll_throttle.forget(row.device_code_hash)

    return DeviceTokenCreated(
        id=pat.id,
        name=pat.name,
        token_prefix=pat.token_prefix,
        scope=pat.scope,  # type: ignore[arg-type]
        created_at=pat.created_at,
        last_used_at=pat.last_used_at,
        expires_at=pat.expires_at,
        workspace_allow=pat.workspace_allow,
        allow_personal=pat.allow_personal,
        token=raw,
        refresh_token=refresh_raw,
        expires_in=ACCESS_TOKEN_TTL_SECONDS,
    )


def _get_live_row_or_404(db: Session, user_code: str) -> DeviceAuthorization:
    """Load by `user_code`, `404` for unknown **or expired** — a stale link reads as gone. An
    already-resolved (approved/denied) row is *not* folded in here, unlike `poll_device_token`'s
    uniform collapse: the consent screen needs to render that state distinctly (e.g. "you already
    approved this"), so `status` is the caller's to branch on."""
    row = db.scalars(
        select(DeviceAuthorization).where(DeviceAuthorization.user_code == user_code)
    ).first()
    if row is None or row.expires_at <= datetime.now(UTC):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=error_body("device_code_not_found", "code not found"),
        )
    return row


@router.get("/{user_code}", response_model=DeviceAuthorizationRead)
def get_device_authorization(
    user_code: str, db: DbSession, _user: CurrentUser
) -> DeviceAuthorization:
    """The consent screen's own read: what was requested, and the code's current status."""
    return _get_live_row_or_404(db, user_code)


def _reject_if_already_resolved(row: DeviceAuthorization) -> None:
    """`409` if `row` isn't `pending` any more: already approved/denied is a state conflict, not a
    missing-resource or permission problem. Shared by `approve` and `deny`, which differ only in
    which status they stamp on success."""
    if row.status != STATUS_PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=error_body(
                "device_code_already_resolved", f"this code was already {row.status}"
            ),
        )


@router.post("/{user_code}/approve", response_model=DeviceAuthorizationRead)
def approve_device_authorization(
    user_code: str, db: DbSession, user: CurrentUser, payload: DeviceApprove | None = None
) -> DeviceAuthorization:
    """Approve a pending device-flow login as the calling account. Does **not** mint the PAT — see
    `DeviceAuthorization`'s own docstring — it only records who approved it, and (ADR 0020) the
    workspace narrowing they chose, which replaces the one the CLI asked for."""
    row = _get_live_row_or_404(db, user_code)
    _reject_if_already_resolved(row)
    if payload is not None:
        require_memberships(db, user.id, payload)
        row.workspace_allow = payload.workspace_allow
        row.allow_personal = payload.allow_personal
    else:
        # What the CLI asked for was never checked against anything: do it now, on the approver.
        require_memberships(
            db,
            user.id,
            DeviceApprove(workspace_allow=row.workspace_allow, allow_personal=row.allow_personal),
        )
    row.status = STATUS_APPROVED
    row.user_id = user.id
    db.commit()
    db.refresh(row)
    return row


@router.post("/{user_code}/deny", response_model=DeviceAuthorizationRead)
def deny_device_authorization(
    user_code: str, db: DbSession, _user: CurrentUser
) -> DeviceAuthorization:
    """Deny a pending device-flow login. Same `409` reasoning as `approve`."""
    row = _get_live_row_or_404(db, user_code)
    _reject_if_already_resolved(row)
    row.status = STATUS_DENIED
    db.commit()
    db.refresh(row)
    return row
