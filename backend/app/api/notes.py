"""``/api/v1/notes`` — the five routes, and nothing else.

Every decision with teeth in it lives one module away: identity in ``refs.py``, authorization in
``app/auth/authorization.py``, the error shape in ``errors.py``, the payload in ``schemas.py``. What
is left here is genuinely just wiring, which is the point — a route that is four lines long has
nowhere to hide a fifth spelling of a rule.

Four things to notice, because all four are load-bearing:

- **No route parses an identifier.** ``NoteFromRef`` resolves it, checks it and hands back a
  ``Note``. That is ADR 0008's "resolve centrally, not per call site" made unavoidable rather than
  merely recommended: there is no identifier in scope to get wrong.
- **No route builds a note query.** A list composes onto ``notes_visible_to``, which already carries
  ``WHERE owner_id = :caller``; ``tests/unit/test_no_unscoped_note_query.py`` fails the build if
  this file ever names ``Note`` inside a ``select()``. Search (KAN-558) is ``notes_matching``, which
  is that same statement with two clauses added, so it is one ``WHERE`` and not two.
- **No route decides a conflict.** ADR 0009's precondition is one call to ``enforce_precondition``,
  so a second write endpoint gets the guarantee by making the same call rather than by
  reimplementing a comparison.
- **No route decides what an empty ``?q=`` means.** ``app/api/search.py`` does, before this module
  is reached, and hands the list route ``None`` or a term that is known to be non-blank.

`/links` and `/backlinks` landed in KAN-566 and are **not** in this file: see ``app/api/links.py``,
which argues the split. The short version is that they are the only routes under ``app/api/`` that
take a bearer and an upstream client as well as a session, so the three-phase body that follows from
that reads as what it is in its own module and as an exception here. They did depend on
``NoteFromRef`` and inherit ADR 0008 for free, exactly as this docstring predicted.

``/versions`` landed in KAN-1064 and **is** in this file, unlike ``/links``/``/backlinks`` — it
needs no bearer and no upstream client, just a scoped read over ``note_version``
(``app/note_versions.py``), so it is the plain wiring this module's docstring describes rather than
the exception ``links.py`` is.

``GET /notes`` is keyset-paged since KAY-140 (``app/api/paging.py``).
"""

import logging
import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.api.concurrency import enforce_precondition
from app.api.container_filter import ContainerScope
from app.api.paging import (
    DEFAULT_LIMIT,
    PageCursor,
    PageLimit,
    after_key,
    decode_cursor,
    encode_cursor,
)
from app.api.refs import AnyStateWritableNoteFromRef, NoteFromRef, WritableNoteFromRef
from app.api.schemas import (
    FolderMove,
    FolderMoved,
    FormatCheck,
    NoteCreate,
    NoteList,
    NoteRead,
    NoteUpdate,
    NoteVersionList,
    NoteVersionRead,
    SearchHit,
    SearchList,
    TrashedNoteRead,
    TrashList,
)
from app.api.search import SearchTerm
from app.api.search_context import match_lines
from app.auth import (
    ROLE_ACCESS,
    Access,
    Principal,
    error_body,
    get_principal,
    note_access,
    notes_in_trash,
    notes_matching,
    notes_visible_to,
    notes_with_paths,
    require_personal_space,
    search_headline,
    search_rank,
    workspace_role_of,
)
from app.db import get_session
from app.folders import FolderMoveError, plan_move, rewrite
from app.identity.models import KayaAccount
from app.integrations.dependencies import OptionalObjectStorageDep
from app.integrations.storage import ObjectStorage, ObjectStorageUnavailable
from app.markdown_format import format_markdown
from app.models import Note
from app.models.attachment import Attachment
from app.note_links import reconcile_note_links, rehome_note_links, resolve_pending_note_links
from app.note_versions import cut_version, note_versions

router = APIRouter(prefix="/api/v1", tags=["notes"])
_log = logging.getLogger("kaya.attachments")

CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
DbSession = Annotated[Session, Depends(get_session)]


@router.post(
    "/notes",
    status_code=status.HTTP_201_CREATED,
    summary="Create a note",
)
def create_note(
    payload: NoteCreate,
    principal: CurrentPrincipal,
    session: DbSession,
    response: Response,
) -> NoteRead:
    """Create a note: personal, or in a workspace the caller may write in.

    The ``ref``, the ``id`` and both timestamps are allocated by Postgres inside the INSERT and read
    back afterwards, never assembled here — ADR 0008 §Decision, and the reason two concurrent
    writers cannot be handed the same ref.

    The owner is the resolved principal and is not a request field. There is no route by which a
    caller can file a note against somebody else's UUID.

    **``workspace_id`` (ADR 0017) is validated before anything is written.** The caller must be an
    ``editor`` or ``owner`` of that workspace, else `403`, never a silent drop of the field. A
    workspace that does not exist answers the same `403` as one the caller is not in, so this is not
    a way to probe which ids exist. Omitted, the note is personal, exactly as every note was before
    workspaces. ``owner_id`` is still the creator, but in a workspace it grants nothing: access is
    the membership.

    KAN-562: the body's ``[[KAN-n]]`` / ``[[EPIC-n]]`` wikilinks are recorded in ``note_link`` in
    the same transaction as the note itself, via ``reconcile_note_links``. The explicit ``flush()``
    before that call is load-bearing — it is what makes ``note.id`` (the edges' foreign key)
    available before the transaction commits, rather than relying on the implicit flush inside
    ``commit()`` to have happened first.

    KAN-563: the same call also resolves any of *this* note's own ``[[Some Title]]`` links against
    notes that already exist, and ``resolve_pending_note_links`` afterward points any *other* note's
    still-unresolved link at this one, in case this note's title is exactly what one was waiting
    for. Both stay inside this same transaction for the reason above — a resolution landing without
    the note it names, or the reverse, is a state nothing here may produce.

    R13/KAN-1064: ``cut_version`` snapshots the created body as the note's first ``note_version``
    row, in the same transaction, so a note's history starts at creation rather than at its first
    edit. Every note gets one, even ``NoteCreate``'s default empty body — "on every body write, no
    heuristic" (BREADBOARD.md's R13) draws no exception for a body that happens to be ``""``.
    """
    if payload.workspace_id is None:
        require_personal_space(principal)
    else:
        role = session.scalars(workspace_role_of(principal, payload.workspace_id)).one_or_none()
        if ROLE_ACCESS.get(role or "", Access.READ) < Access.WRITE:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=error_body(
                    "workspace_forbidden",
                    "you cannot create notes in that workspace; it needs an editor or owner role",
                ),
            )

    note = Note(owner_id=principal.id, **payload.model_dump())
    session.add(note)
    session.flush()
    reconcile_note_links(session, note)
    resolve_pending_note_links(session, note)
    cut_version(session, note, principal)
    session.commit()
    session.refresh(note)

    # The canonical form, which the ref resolver accepts back verbatim (ADR 0008's round trip).
    response.headers["Location"] = f"{router.prefix}/notes/{note.ref}"
    return NoteRead.of(note)


@router.get("/notes", summary="List the caller's notes, or search them with ?q=")
def list_notes(
    principal: CurrentPrincipal,
    session: DbSession,
    term: SearchTerm,
    container: ContainerScope,
    response: Response,
    limit: PageLimit = DEFAULT_LIMIT,
    cursor: PageCursor = None,
) -> NoteList | SearchList:
    """Every note the caller may read, newest first — or, with ``?q=``, the ones that match it.

    Scoped in SQL by ``notes_visible_to``, not filtered afterwards: SLICES §V1 asks for another
    user's note to be *omitted* rather than fetched and hidden, and only the ``WHERE`` can say which
    happened. Composing here cannot lose that clause (KAN-535), and ``notes_matching`` composes onto
    the very same statement, so KAN-558's "another user's matching note must never appear" is that
    one clause rather than a second implementation of it.

    "The caller's notes" means every note they may read: their personal notes and every note in each
    workspace they belong to (ADR 0017). Both halves are in the one SQL clause.

    **Two orders, because they answer two different questions, and each one is deterministic.**

    - No ``q``: ``updated_at DESC, id DESC``. The second column is not decoration — two notes
      written inside one transaction share an ``updated_at`` (``now()`` is transaction start time,
      per the model's own comment), so without a tie-break the order would be whatever Postgres felt
      like, and V4's "identical queries return results in a deterministic order" would already be
      false here. ``KayaClient.list_notes``' docstring depends on this order.
    - With ``q``: ``ts_rank DESC, id DESC``. Relevance is the only useful order for a search and a
      meaningless one for a list, so this is one order per request rather than one rule bent twice.
      The tie-break is the same column for the same reason; see ``notes_matching``, which owns both
      halves of the search order so they cannot be applied separately.

    The branch below chooses a **statement** and stops — the shape ``app/api/refs.py``'s
    ``resolve_note`` uses, for the same reason: one ``session.scalars``, one ``NoteList``, so there
    is no second code path in which projection, scoping or the envelope could differ. What ``?q=``
    means when it is empty is decided in ``app/api/search.py`` and has already happened by the time
    this function runs.

    **Paged (KAY-140), keyset not offset.** ``limit`` (default 50, max 200) bounds the page and
    ``next_cursor`` (also the ``X-Next-Cursor`` header, as pandan's) is ``null`` on the last one.
    The cursor carries ``q`` and the order's last ``(key, id)``; see ``app/api/paging.py``. One more
    row than asked is fetched to know whether a next page exists, so no ``COUNT`` runs.

    ``?workspace_id=<id>|personal`` narrows to one container (``container_filter.py``), bound into
    the cursor like ``q``. A search composes with it.
    """
    rank = None if term is None else search_rank(term)
    statement = (
        notes_visible_to(principal).order_by(Note.updated_at.desc(), Note.id.desc())
        if term is None
        else notes_matching(principal, term)
    )
    if container.clause is not None:
        statement = statement.where(container.clause)
    scope = container.scope("notes")
    if cursor is not None:
        key, last_id = decode_cursor(cursor, term, scope)
        statement = statement.where(
            after_key(Note.updated_at if rank is None else rank, key, last_id)
        )
    headline = None if term is None else search_headline(term)
    if headline is not None:
        statement = statement.add_columns(headline)
    rows = session.execute(statement.limit(limit + 1)).all()
    notes = [row[0] for row in rows]
    headlines = [row[1] if headline is not None else None for row in rows]
    next_cursor = None
    if len(notes) > limit:
        notes = notes[:limit]
        last = notes[-1]
        if rank is None:
            next_cursor = encode_cursor(None, last.updated_at, last.id, scope)
        else:
            last_rank = session.scalar(select(rank).where(Note.id == last.id))
            next_cursor = encode_cursor(term, float(last_rank), last.id, scope)
        response.headers["X-Next-Cursor"] = next_cursor
    if term is None:
        return NoteList(notes=[NoteRead.of(note) for note in notes], next_cursor=next_cursor)
    hits = [
        SearchHit(**NoteRead.of(note).model_dump(), context=match_lines(found))
        for note, found in zip(notes, headlines, strict=False)
    ]
    return SearchList(notes=hits, next_cursor=next_cursor)


@router.get("/notes/trash", summary="List the caller's trashed notes, newest-trashed first")
def list_trash(
    principal: CurrentPrincipal,
    session: DbSession,
    container: ContainerScope,
    response: Response,
    limit: PageLimit = DEFAULT_LIMIT,
    cursor: PageCursor = None,
) -> TrashList:
    """KAY-139: the notes the caller deleted (or could read and a collaborator deleted), paged like
    ``GET /notes`` with the same default and cap. Declared **before** ``/notes/{ref}`` so ``trash``
    is not parsed as a ref. ``deleted_at DESC, id DESC``; the cursor is scoped to the trash."""
    statement = notes_in_trash(principal).order_by(Note.deleted_at.desc(), Note.id.desc())
    if container.clause is not None:
        statement = statement.where(container.clause)
    scope = container.scope("trash")
    if cursor is not None:
        key, last_id = decode_cursor(cursor, None, scope)
        statement = statement.where(after_key(Note.deleted_at, key, last_id))
    notes = list(session.scalars(statement.limit(limit + 1)))
    next_cursor = None
    if len(notes) > limit:
        notes = notes[:limit]
        next_cursor = encode_cursor(None, notes[-1].deleted_at, notes[-1].id, scope)
        response.headers["X-Next-Cursor"] = next_cursor
    return TrashList(
        notes=[TrashedNoteRead.model_validate(note) for note in notes], next_cursor=next_cursor
    )


@router.get("/notes/{ref}", summary="Read one note by NOTE-n or by id")
def get_note(note: NoteFromRef) -> NoteRead:
    """One note, addressed as ``NOTE-12``, ``note-12`` or ``12``.

    The whole route is the dependency. Both spellings produce byte-identical bodies on a hit and
    byte-identical `404`s on a miss because there is nothing in this function that could tell them
    apart — see ``app/api/refs.py``.
    """
    return NoteRead.of(note)


@router.get(
    "/notes/{ref}/versions",
    summary="Every version of a note's body, newest first",
)
def list_note_versions(
    note: NoteFromRef, session: DbSession, principal: CurrentPrincipal
) -> NoteVersionList:
    """R13/KAN-1064: every snapshot ``cut_version`` has ever cut for this note.

    A four-line route over ``app/note_versions.py``'s ``note_versions``, the same shape every other
    route in this file is — the query, the scoping and the order are all decided one module away.
    ``note.id`` has already been through ``NoteFromRef`` and therefore ``authorize_note`` by the
    time it reaches ``note_versions``, which is what lets that function build a statement over a
    table with no owner column of its own and still be correctly scoped (see its docstring, and
    ``app/models/note_version.py``'s).

    Full bodies, not snippets: see ``NoteVersionRead``'s docstring for the preview-endpoint design
    call this response shape *is* — there is no separate preview route, on purpose.

    A note with exactly one save (its own creation) still returns one row, never an empty list —
    ``create_note`` cuts a version too, so "no history yet" is not a state this note can be in once
    it exists.
    """
    versions = list(session.scalars(note_versions(note.id)))
    # One lookup for every distinct actor's email, so the SPA can say "You" or name a teammate.
    # `kaya_account` is read by primary key only; a deleted account's actor_user_id is NULL already.
    actor_ids = {v.actor_user_id for v in versions if v.actor_user_id is not None}
    emails: dict[uuid.UUID, str] = {}
    if actor_ids:
        rows = session.execute(
            select(KayaAccount.id, KayaAccount.email).where(KayaAccount.id.in_(actor_ids))
        )
        emails = {row.id: row.email for row in rows}
    return NoteVersionList(versions=[NoteVersionRead.of(v, emails, principal.id) for v in versions])


@router.post("/notes/move-folder", summary="Move or rename a folder")
def move_folder(
    payload: FolderMove, principal: CurrentPrincipal, session: DbSession
) -> FolderMoved:
    """Rewrite the leading path prefix ``from`` to ``to`` on every note under it **in one
    container**, in one transaction (KAN-2000, ADR 0008 amendment). Returns ``{"moved": n}``.

    A folder is only a view of ``note.path``; there is no folder table to rename, so this is the
    bulk form of ``PATCH {"path": ...}`` and behaves the same per note: ``path`` is the one column
    that changes, ``updated_at`` is restamped by the column's ``onupdate``, no body is touched so
    no version is cut and no link is rewritten (identity is ``NOTE-n``). ``from == to`` (after
    normalising slashes) is a no-op returning ``0``. A note whose path is exactly ``from`` is a leaf
    named like the folder and is left alone. Unguarded by ``if_updated_at``, like any metadata-only
    write (ADR 0009).

    **A path is relative to its container (ADR 0017)**, so the same folder name in a personal space
    and in a workspace are different folders. ``workspace_id`` names the container: omitted is the
    caller's personal space, and a workspace needs an ``editor`` or ``owner`` role, else `403`.
    ``notes_with_paths`` repeats that check in SQL, so a forgotten check here still moves nothing.
    """
    if payload.workspace_id is None:
        require_personal_space(principal)
    else:
        role = session.scalars(workspace_role_of(principal, payload.workspace_id)).one_or_none()
        if ROLE_ACCESS.get(role or "", Access.READ) < Access.WRITE:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=error_body(
                    "workspace_forbidden",
                    "you cannot move folders in that workspace; it needs an editor or owner role",
                ),
            )
    try:
        origin, destination = plan_move(payload.source, payload.target)
        if origin == destination:
            return FolderMoved(moved=0)
        changes: dict[Note, str] = {}
        for note in session.scalars(notes_with_paths(principal, payload.workspace_id)):
            moved_path = rewrite(note.path, origin, destination)
            if moved_path is not None:
                changes[note] = moved_path
    except FolderMoveError as error:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=error_body("invalid_folder_move", str(error)),
        ) from error
    for note, moved_path in changes.items():
        note.path = moved_path
    session.commit()
    return FolderMoved(moved=len(changes))


def _authorize_container_move(
    session: Session, principal: Principal, note: Note, destination: int | None
) -> None:
    """ADR 0017's amendment: leaving a container needs ``MANAGE``, entering one ``WRITE``.

    A personal note's owner has ``MANAGE``; in a workspace only an ``owner`` role does, so an
    editor cannot move a note out of the workspace. Both refusals are `403`; a destination the
    caller is not in answers the same as one that does not exist.
    """
    source_role = (
        session.scalars(workspace_role_of(principal, note.workspace_id)).one_or_none()
        if note.workspace_id is not None
        else None
    )
    if (note_access(principal, note, source_role) or Access.READ) < Access.MANAGE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=error_body(
                "note_forbidden",
                "moving a note out of a workspace needs the owner role in it",
            ),
        )
    if destination is None:
        require_personal_space(principal)
    else:
        role = session.scalars(workspace_role_of(principal, destination)).one_or_none()
        if ROLE_ACCESS.get(role or "", Access.READ) < Access.WRITE:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=error_body(
                    "workspace_forbidden",
                    "you cannot move notes into that workspace; it needs an editor or owner role",
                ),
            )


@router.patch("/notes/{ref}", summary="Edit a note, or move it")
def update_note(
    note: WritableNoteFromRef,
    payload: NoteUpdate,
    session: DbSession,
    response: Response,
    principal: CurrentPrincipal,
) -> NoteRead:
    """Change ``title``, ``body``, ``path`` and/or ``workspace_id``. Omitted fields are left alone.

    ``workspace_id`` moves the note to another container (a workspace id, or ``null`` for personal):
    ``MANAGE`` on the source, ``WRITE`` on the destination, link edges re-resolved inside the new
    container, ref and path unchanged (ADR 0017's amendment). It must be sent explicitly; sending
    the note's current container is a no-op.

    Moving a note between folders is this route with ``{"path": "…"}`` and nothing else — one
    column, no link rewriting, nothing to break (ADR 0008). There is no separate move endpoint
    because there is no separate operation.

    **Two write semantics, and which one you get is the caller's choice** (ADR 0009). Send
    ``if_updated_at`` and the write is guarded: an ``updated_at`` that has moved on is a `409`
    carrying both versions, and nothing is written. Omit it and the write is a plain
    last-write-wins overwrite — specified, so that `curl` and a `kaya note edit` that omits
    `--if-updated-at` both work without a read-first dance. The precondition is a guarantee
    available to clients that want it, not a tax on every caller, so do not make it required.

    The guard runs **before** anything is applied, which is what makes a refused write atomic: a
    `PATCH` carrying a title and a body is rejected whole rather than leaving the title applied and
    the body not. See ``app/api/concurrency.py`` for why a metadata-only write is unguarded even
    when it carries a stale precondition.

    KAN-562: a write that touches ``body`` reconciles ``note_link`` in the same transaction —
    removed wikilinks disappear, added ones appear, and one left untouched is not re-written. A
    title- or path-only edit does not scan anything: ``find_wikilinks`` / ``find_note_title_links``
    read the body, and a save that never changed it cannot have changed what the body links to.

    KAN-563: a write that touches ``title`` calls ``resolve_pending_note_links`` — a rename can
    make this note satisfy some *other* note's still-unresolved ``[[Some Title]]`` link, and that
    other row would otherwise wait forever for a save of its own that has no reason to happen. This
    runs independently of whether ``body`` also changed in the same request, and it runs after
    ``note.title`` has already been assigned above, so it always resolves against the new value.

    R13/KAN-1064/1066: a write that touches ``body`` also calls ``cut_version`` — a snapshot of the
    body this write just set, in the same transaction as the update it belongs to. A title- or
    path-only edit cuts nothing, matching the wikilink reconcile immediately above it: neither one
    has a reason to run over a body that did not change. **This is also how a restore works** —
    KAN-1066's "restore a version" is nothing more than this same route called with ``body`` set to
    an old version's content, so a restore is guarded by the identical precondition, reconciles
    wikilinks the identical way, and cuts its own new version the identical way. No branch in this
    function knows or needs to know that a particular call was a restore.
    """
    enforce_precondition(session, note, payload)

    moving = "workspace_id" in payload.model_fields_set and (
        payload.workspace_id != note.workspace_id
    )
    if moving:
        _authorize_container_move(session, principal, note, payload.workspace_id)

    changes = payload.changes()
    if payload.format:
        # KAN-1814. After the guard, before anything is applied: a refused write formats nothing,
        # and a formatted one is still ONE write — the same transaction, version and link
        # reconcile as any other body change. With no body sent, the *stored* one is formatted, and
        # a result identical to what is stored is no change at all (no restamp, no version cut).
        formatted = format_markdown(changes.get("body", note.body))
        response.headers["X-Kaya-Format"] = (
            f"skipped; {formatted.reason}" if formatted.outcome == "skipped" else formatted.outcome
        )
        if "body" in changes or formatted.text != note.body:
            changes["body"] = formatted.text
    for field, value in changes.items():
        setattr(note, field, value)

    # An empty PATCH is a legal no-op and must not restamp `updated_at` — that value is ADR 0009's
    # concurrency token, and a write that moves it without changing anything would invalidate every
    # other client's precondition for no reason. SQLAlchemy would emit no UPDATE anyway; committing
    # only when something changed says so out loud.
    if moving:
        note.workspace_id = payload.workspace_id
    if changes or moving:
        if moving:
            session.flush()
            rehome_note_links(session, note)
        if "body" in changes:
            reconcile_note_links(session, note)
            cut_version(session, note, principal)
        if "title" in changes:
            resolve_pending_note_links(session, note)
        session.commit()
        session.refresh(note)

    return NoteRead.of(note)


@router.get("/notes/{ref}/format-check", summary="Would formatting change this note?")
def check_format(note: NoteFromRef) -> FormatCheck:
    """KAN-1814: report whether ``PATCH`` with ``format: true`` would change the stored body.

    Read-only — nothing is written, ``updated_at`` does not move. The agent hint ("run `kaya note
    format`") and ``--check`` are both this call.
    """
    result = format_markdown(note.body)
    return FormatCheck(
        changed=result.outcome == "formatted",
        changed_lines=result.changed_lines,
        reason=result.reason,
    )


@router.delete(
    "/notes/{ref}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Move a note to the trash",
)
def delete_note(note: WritableNoteFromRef, session: DbSession) -> Response:
    """Move the note to the trash (KAY-139). `204`, no body.

    A **soft** delete: the row keeps its ref, versions and link edges, and every other route now
    answers `404` for it until ``POST /notes/{ref}/restore``. ``updated_at`` is deliberately left
    alone (``flag_modified`` puts the unchanged value in the ``UPDATE``, which stops the column's
    ``onupdate`` firing): trashing is not a body write and the concurrency token (ADR 0009) must not
    move for it. ``DELETE /notes/{ref}/purge`` is the only hard delete.

    The ref is never reused either way (ADR 0008).
    """
    note.deleted_at = func.now()
    flag_modified(note, "updated_at")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _require_in_trash(note: Note) -> None:
    if note.deleted_at is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=error_body(
                "note_not_in_trash",
                f"{note.ref} is not in the trash; restore and purge need a trashed note",
            ),
        )


@router.post("/notes/{ref}/restore", summary="Restore a note from the trash")
def restore_note(note: AnyStateWritableNoteFromRef, session: DbSession) -> NoteRead:
    """Take a trashed note out of the trash, as it was: same ref, id, body, ``updated_at``,
    versions and link edges (none were touched). `409 note_not_in_trash` for a live note.

    Other notes' still-unresolved ``[[Title]]`` links to this title are resolved now
    (``resolve_pending_note_links``), because the title was invisible to resolution while trashed.
    """
    _require_in_trash(note)
    note.deleted_at = None
    flag_modified(note, "updated_at")
    session.flush()
    resolve_pending_note_links(session, note)
    session.commit()
    session.refresh(note)
    return NoteRead.of(note)


def _delete_objects(storage: ObjectStorage | None, keys: list[str]) -> None:
    for key in keys:
        try:
            if storage is None:
                raise ObjectStorageUnavailable("object storage is not configured")
            storage.delete(key)
        except ObjectStorageUnavailable:
            _log.warning("attachment object left behind after purge", extra={"object_key": key})


@router.delete(
    "/notes/{ref}/purge",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Permanently delete a trashed note",
)
def purge_note(
    note: AnyStateWritableNoteFromRef, session: DbSession, storage: OptionalObjectStorageDep
) -> Response:
    """The only hard delete: the row, its versions, links and attachment rows go, and cannot come
    back. Refuses a live note (`409 note_not_in_trash`), so a purge is always a second, explicit
    step after the delete. The ref is never reused (ADR 0008).

    The attachment *objects* go too (KAY-232), but only after the row delete has committed: a
    storage failure is logged and leaves orphaned objects, never a note that cannot be purged.
    Soft delete and restore never touch objects."""
    _require_in_trash(note)
    keys = list(
        session.execute(select(Attachment.r2_key).where(Attachment.note_id == note.id)).scalars()
    )
    session.delete(note)
    session.commit()
    _delete_objects(storage, keys)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
