"""``/api/v1/notes/{ref}/attachments`` — R14, KAN-1067 (upload) and KAN-1068 (authenticated render).

Two routes, and both are reached exactly like a note itself: through ``NoteFromRef``, so a caller
who cannot see the note cannot upload to it or read from it either. The `403`/`404` split is
inherited rather than reimplemented — the same shape ``app/api/links.py`` argues for `/links` and
`/backlinks`. ``attachment`` has **no owner column** (see ``app/models/attachment.py``): the only
thing that scopes either route to the right caller is the note that already went through
``authorize_note``, which is why KAN-1069's mutation test targets the ``WHERE`` clause in
``get_attachment`` directly rather than a query this module never writes.

**Upload never redirects to R2 and reads never hand back an R2 URL.**
``app/integrations/storage.py`` says why: every byte crosses through this process, so the same
authorization check that guards a note's own body guards every attachment on it too, and nothing
that identifies a private object ever sits in a URL a browser could cache, bookmark or leak through
a referrer header — the same argument CLAUDE.md makes for the bearer staying in `sessionStorage`.
"""

import logging
from collections.abc import Callable, Coroutine
from pathlib import PurePosixPath
from typing import Annotated, Any
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from fastapi.routing import APIRoute
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.refs import NoteFromRef, WritableNoteFromRef
from app.api.schemas import AttachmentRead
from app.auth import error_body
from app.config import Settings, get_settings
from app.db import get_session
from app.integrations.dependencies import ObjectStorageDep, OptionalObjectStorageDep
from app.integrations.storage import ObjectStorageUnavailable
from app.models.attachment import Attachment

DbSession = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

MAX_EXTENSION_LENGTH = 16
"""Room for anything a real filename carries (`.jpeg`, `.tar.gz` would only keep `.gz`) and no
more — an "extension" this long is not one, and the object key is not the place to find out."""

DEFAULT_CONTENT_TYPE = "application/octet-stream"
FILENAME_MAX = 255
_log = logging.getLogger("kaya.attachments")


def _extension(filename: str | None) -> str:
    """The caller-supplied filename's suffix, cleaned to ASCII alphanumerics and capped — never the
    filename itself. ``PurePosixPath`` rather than a bare `rsplit('.')`: it is what already knows a
    name with no dot has no suffix, without this function re-deriving that rule.

    The result is cosmetic — it survives into the object key so a downloaded file keeps a plausible
    extension — and it is deliberately not trusted for anything a security decision could hang on;
    `content_type`, stored separately, is what a reader acts on.
    """
    if not filename:
        return ""
    suffix = PurePosixPath(filename).suffix
    cleaned = "".join(character for character in suffix if character.isalnum())
    cleaned = cleaned[:MAX_EXTENSION_LENGTH].lower()
    return f".{cleaned}" if cleaned else ""


def display_name(filename: str | None) -> str | None:
    """The caller's filename reduced to a safe display name: basename only, control characters
    gone, capped. ``None`` when nothing is left. Display and download name only, never a path."""
    if not filename:
        return None
    base = filename.replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(c for c in base if c.isprintable()).strip()
    return cleaned[:FILENAME_MAX] or None


def object_key(note_id: int, filename: str | None) -> str:
    """``{note_id}/{uuid4}{ext}`` — R14's namespacing, and the whole of why a filename can never
    collide with, overwrite or path-traverse out of another note's objects. The UUID is what makes
    the key unique regardless of what — if anything — the caller called the file; the note id
    prefix is what makes "every object for this note" a cheap bucket-side listing, though nothing
    here uses that yet.
    """
    return f"{note_id}/{uuid4().hex}{_extension(filename)}"


ALLOWED_TYPES = frozenset(
    {
        "image/png",
        "image/jpeg",
        "image/gif",
        "image/webp",
        "image/avif",
        "application/pdf",
        "application/json",
        "application/zip",
        "text/plain",
        "text/markdown",
        "text/csv",
    }
)
"""What an upload may declare. **`image/svg+xml` is deliberately absent**: an SVG is a document that
can carry script, and refusing it is cheaper and safer than proving every serving path neutralises
it. Anything outside this set is a `415`."""

INLINE_TYPES = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp", "image/avif"})
"""The only types served `inline`; everything else is `Content-Disposition: attachment`."""

_SIGNATURES: dict[str, tuple[tuple[int, bytes], ...]] = {
    "image/png": ((0, b"\x89PNG\r\n\x1a\n"),),
    "image/jpeg": ((0, b"\xff\xd8\xff"),),
    "image/gif": ((0, b"GIF87a"), (0, b"GIF89a")),
    "image/webp": ((0, b"RIFF"),),
    "image/avif": ((4, b"ftyp"),),
    "application/pdf": ((0, b"%PDF-"),),
    "application/zip": ((0, b"PK\x03\x04"), (0, b"PK\x05\x06")),
}
SNIFF_BYTES = 4096
TEXT_TYPES = frozenset({"application/json", "text/plain", "text/markdown", "text/csv"})

# Multipart framing around the file part; a `Content-Length` this far over the cap is refused
# before a byte of the body is read.
_ENVELOPE_SLACK = 64 * 1024


def _refuse_type(code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        detail=error_body(code, message),
    )


def _too_large(max_bytes: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        detail=error_body("attachment_too_large", f"attachments are capped at {max_bytes} bytes"),
    )


def _declared_type(upload: UploadFile) -> str:
    declared = (upload.content_type or DEFAULT_CONTENT_TYPE).split(";")[0].strip().lower()
    if declared not in ALLOWED_TYPES:
        raise _refuse_type(
            "attachment_type_not_allowed", f"{declared or 'this'} files cannot be attached"
        )
    return declared


def _check_bytes_match(declared: str, head: bytes) -> None:
    """A declared type is only a claim: a binary type must start with its signature and a text type
    must be UTF-8 with no NUL, or the upload is a `415`: a script cannot ride in as `image/png`."""
    signatures = _SIGNATURES.get(declared)
    if signatures is not None:
        if not any(head[offset : offset + len(sig)] == sig for offset, sig in signatures):
            raise _refuse_type("attachment_type_mismatch", f"the file's bytes are not {declared}")
        return
    try:
        head.decode("utf-8")
    except UnicodeDecodeError as exc:
        # A 4 KiB prefix can end mid-character; only a failure before the tail is real.
        if exc.start < len(head) - 4:
            raise _refuse_type(
                "attachment_type_mismatch", f"the file's bytes are not {declared}"
            ) from exc
    if b"\x00" in head:
        raise _refuse_type("attachment_type_mismatch", f"the file's bytes are not {declared}")


def _measure_capped(upload: UploadFile, max_bytes: int) -> int:
    """The size of the spooled upload, refused past ``max_bytes``. Starlette has already streamed
    the body into a temp file that spills to disk, so nothing here holds the file in memory; the
    storage client then reads ``upload.file`` in chunks rather than from a ``bytes`` copy."""
    file = upload.file
    file.seek(0, 2)
    size = file.tell()
    if size > max_bytes:
        raise _too_large(max_bytes)
    file.seek(0)
    return size


class _CappedUploadRoute(APIRoute):
    """Refuse a declared `Content-Length` over the cap with a `413` *before* FastAPI parses the
    multipart body, so an oversize upload costs no disk or memory."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            max_bytes = get_settings().r2_upload_max_bytes
            declared = request.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > max_bytes + _ENVELOPE_SLACK:
                raise _too_large(max_bytes)
            return await original(request)

        return handler


router = APIRouter(prefix="/api/v1", tags=["attachments"], route_class=_CappedUploadRoute)


@router.post(
    "/notes/{ref}/attachments",
    status_code=status.HTTP_201_CREATED,
    summary="Upload a file, attached to a note",
)
def create_attachment(
    note: WritableNoteFromRef,
    session: DbSession,
    storage: ObjectStorageDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
) -> AttachmentRead:
    """Stream ``file`` to R2 under a key namespaced by ``note.id`` (never the caller's filename
    verbatim — see ``object_key``), record the row, and return the markdown reference to insert
    into the note body. The note itself is never touched — inserting the returned `markdown` into
    `body` is a caller's own `PATCH`, exactly as a wikilink is typed rather than injected here.

    The size cap (`_measure_capped`, and `Content-Length` before the body is parsed), the type
    allowlist and the signature check all run **before** anything reaches storage, so a refused
    upload never becomes an object somebody has to clean up.
    """
    content_type = _declared_type(file)
    size = _measure_capped(file, settings.r2_upload_max_bytes)
    _check_bytes_match(content_type, file.file.read(SNIFF_BYTES))
    file.file.seek(0)
    key = object_key(note.id, file.filename)
    name = display_name(file.filename)

    try:
        storage.put(key, file.file, content_type=content_type)
    except ObjectStorageUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=error_body("attachment_storage_unavailable", "could not reach object storage"),
        ) from exc

    attachment = Attachment(
        note_id=note.id,
        r2_key=key,
        content_type=content_type,
        size_bytes=size,
        filename=name,
    )
    session.add(attachment)
    session.commit()
    session.refresh(attachment)

    alt = name or "attachment"
    return AttachmentRead.of(attachment, note_ref=note.ref, alt=alt)


@router.get(
    "/notes/{ref}/attachments",
    summary="List a note's attachments",
)
def list_attachments(note: NoteFromRef, session: DbSession) -> list[AttachmentRead]:
    """Every attachment on the note, oldest first. Scoped by `note_id`, like the fetch below."""
    rows = session.execute(
        select(Attachment).where(Attachment.note_id == note.id).order_by(Attachment.id)
    ).scalars()
    return [
        AttachmentRead.of(row, note_ref=note.ref, alt=row.filename or "attachment") for row in rows
    ]


def attachment_not_found() -> HTTPException:
    """The one refusal both branches of `get_attachment` raise, as a value — same shape as
    `refs.invalid_note_ref` — so a missing row and a wrong-note row answer with byte-identical
    bodies. That identity is deliberate: telling them apart would confirm to a caller that *some*
    attachment exists at an id it does not own, which is exactly the disclosure KAN-1069 exists to
    rule out.
    """
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=error_body("attachment_not_found", "no such attachment"),
    )


@router.get(
    "/notes/{ref}/attachments/{attachment_id}",
    summary="Fetch one attachment's bytes, authorized exactly like the note",
)
def get_attachment(
    note: NoteFromRef,
    attachment_id: int,
    session: DbSession,
    storage: ObjectStorageDep,
) -> Response:
    """The raw bytes, with the `Content-Type` recorded at upload. Never a redirect and never an R2
    URL — see the module docstring.

    **The `WHERE` below is the whole of this route's authorization**, and it is why KAN-1069's
    mutation targets it rather than `authorize_note` itself: `note` already passed through that
    check (a `404`/`403` for a note the caller cannot see never reaches this line), so the only
    thing left to get wrong is scoping *this* table to *that* note — `Attachment.note_id == note.id`
    is the one clause standing between "this caller's note" and "any attachment in the database",
    the identical shape `note_link`'s CLAUDE.md rule describes for a table with no owner column of
    its own.
    """
    attachment = session.execute(
        select(Attachment).where(Attachment.id == attachment_id, Attachment.note_id == note.id)
    ).scalar_one_or_none()
    if attachment is None:
        raise attachment_not_found()

    found = storage.get(attachment.r2_key)
    if found is None:
        # The row exists but the object does not — an upload that never finished, or an object
        # deleted bucket-side out from under kaya. Same `404` a caller gets for a row that never
        # existed: there is nothing more specific to say that is not also a disclosure.
        raise attachment_not_found()

    # Whatever the type, the browser must not sniff it into something executable; only raster
    # images render inline, every other type downloads, and the sandbox CSP neutralises the rest.
    disposition = "inline" if attachment.content_type in INLINE_TYPES else "attachment"
    if attachment.filename:
        disposition += f"; filename*=UTF-8''{quote(attachment.filename, safe='')}"
    return Response(
        content=found.body,
        media_type=attachment.content_type,
        headers={
            "Content-Disposition": disposition,
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.delete(
    "/notes/{ref}/attachments/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete one attachment",
)
def delete_attachment(
    note: WritableNoteFromRef,
    attachment_id: int,
    session: DbSession,
    storage: OptionalObjectStorageDep,
) -> Response:
    """Remove the row, then the object. Needs WRITE on the note (ADR 0017), and the same
    `Attachment.note_id == note.id` clause as the fetch. A body that still links to the file is the
    caller's to edit: the link then renders as a chip or image that cannot be loaded.

    The object goes after the row commits, so a storage failure leaves an orphan, never an
    attachment that cannot be deleted (the same order as a note purge)."""
    attachment = session.execute(
        select(Attachment).where(Attachment.id == attachment_id, Attachment.note_id == note.id)
    ).scalar_one_or_none()
    if attachment is None:
        raise attachment_not_found()
    object_name = attachment.r2_key
    session.delete(attachment)
    session.commit()
    if storage is not None:
        try:
            storage.delete(object_name)
        except ObjectStorageUnavailable:
            _log.warning(
                "attachment object left behind after delete", extra={"object_key": object_name}
            )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
