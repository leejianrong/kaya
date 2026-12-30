"""The only thing in the suite that speaks to ``/api/v1``.

Two read methods in V2a — ``list_notes`` and ``get_note`` — matching SLICES §V2a's deliberately
minimal verb set, because the slice is about the layer and not the breadth. **KAN-551 adds the four
writes**, one per route in `backend/app/api/notes.py`, and there are four rather than five because
``move_note`` is not a route: ADR 0008 makes moving a note a `PATCH` to one column, so it delegates
to ``update_note`` and issues a byte-identical request. **KAN-566 adds two more reads**, ``links``
and ``backlinks``, one per route in `backend/app/api/links.py` — and the pair is worth reading
together, because they are the clearest illustration in this file of what attaching schema knowledge
at the call actually buys. ``links`` returns a collection of a **new** noun with its own envelope,
its own columns and an empty prose allow-list; ``backlinks`` returns a collection of *notes*,
because the API answers it with the very same ``NoteList`` a plain list does, so it is
``list_notes`` at a different URL and inherits every shaping decision that one already made.

**Every method returns a ``Payload``, never a response body.** That is ADR 0004 applied at its
sharpest point. Pandan's client returns a raw dict, its CLI shapes that dict, and its MCP adapter —
calling the same client — inherited none of the shaping and pays 11.4× per task for it. A ``dict``
crossing this boundary is an invitation for the next adapter to format it locally, and the
invitation is always accepted. So the schema knowledge that shaping needs (which fields are prose,
which make the default row, what the envelope is called) is attached *here*, where the call was
made, and travels with the data.

**R12 (KAN-1060..1063) adds ``export_note``/``export_all``/``import_note``/``import_dir``**, the
export/import round trip `docs/roadmap/BREADBOARD.md` shapes, plus ``claim_note`` for
``PUT /api/v1/notes/{ref}`` (KAN-1061, `backend/app/api/note_claim.py`) — the one new route this
epic needed, so a re-import whose ``kaya_ref`` is free gets that exact ref back rather than a fresh
one, per ADR 0008 §Decision. ``import_note``/``import_dir`` try ``claim_note`` first whenever the
source file names a ``kaya_ref``, and fall back to the ordinary ``create_note`` (a fresh, server-
minted ref) only when the claim is refused — taken, or not a well-formed ref this route accepts —
or when the file names none at all. See ``_import_document`` for the whole decision.

### The transport seam

``client`` is injectable, the same shape as ``PandanIdentityUpstream`` in
`backend/app/auth/upstream.py`, and it carries the same asymmetry warning for the same reason.
Tests drive it with an ``httpx.MockTransport``: no network, no live backend, no PAT anywhere near
this repository.

It is also the named place retry-with-backoff would land if KAN-666's measurement asks for it — see
``_request``. Nothing retries today, and nothing should start to without that measurement, because
a retry over a 21.8 s cold introspection makes an outage take a multiple of the timeout to report.
"""

import mimetypes
import re
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote, unquote, urlencode

import httpx

from kaya_client import sections
from kaya_client.errors import RETRY_AFTER_KEY, ApiError, TransportError, UsageError
from kaya_client.frontmatter import PATH_KEY, REF_KEY, TITLE_KEY, compose_document, parse_document
from kaya_client.history import number_versions, unified_diff
from kaya_client.payloads import Payload, Record
from kaya_client.tree import one_level

# --------------------------------------------------------------------------- the deadline
#
# THE INVARIANT (KAN-716):
#
#     DEFAULT_READ_TIMEOUT  >  backend connect budget + backend read budget  +  handling margin
#              40.0 s       >            5.0 s        +        30.0 s        +      5.0 s
#
# The right-hand side is `KAYA_PANDAN_CONNECT_TIMEOUT_SECONDS` and
# `KAYA_PANDAN_READ_TIMEOUT_SECONDS` in `backend/app/config.py`, the two budgets KAN-666 split the
# introspection deadline into. A request that misses the principal cache pays both before kaya has
# looked at a note, so they are a floor under how long the *server* may legitimately take, and a
# client deadline under that floor abandons a request the backend was about to answer — the exact
# failure KAN-666 exists to prevent, one layer out, and reported as a `TransportError` on a working
# credential.
#
# Neither number can see the other: ADR 0004 points the dependency arrow at this package, so the
# backend may not import it, and this package may not import the backend. The alarm therefore lives
# where the change that breaks the invariant would actually be made —
# `backend/tests/unit/test_client_deadline_outlasts_auth.py`, which reads `DEFAULT_READ_TIMEOUT`
# below out of this file's AST and compares it against the live `Settings` defaults. Raising the
# backend's read budget past what this constant tolerates is a red test there, with this file named
# in the message. That guard owns the arithmetic; the numbers written above are today's values and
# are prose.
#
# ---------------------------------------------------------------------------------------------
# AND THE DECISION NOT TO MAKE THIS PER-CALL (KAN-551, recorded here because this is where someone
# would go to do it):
#
# The obvious next request is a per-verb or per-call deadline — "a `delete` should not wait forty
# seconds", "an upload needs longer". Its premise is false for kaya. The dominant term in the
# number above is *authentication*, which every request pays on a cache miss whatever the verb is:
# a `POST /notes` behind a cold introspection waits exactly as long as a `GET`, because both are
# blocked on the same call to pandan before kaya has looked at a note. What genuinely would differ
# is a large upload, and that is httpx's `write` phase — already on the connect budget, for the
# reason DEFAULT_CONNECT_TIMEOUT documents: httpx charges `write` per write operation rather than
# per upload, so a big body does not accumulate against it.
#
# What a knob would cost is the guard. `test_client_deadline_outlasts_auth.py` reads **one**
# constant out of this file's AST and checks it against the backend's two. Per-call overrides mean
# either N constants for it to find or a caller free to pass a number below the floor, and either
# way the coupling KAN-716 existed to make *checkable* is re-broken one layer out — with the added
# insult that the layer doing the breaking is the one the guard was written to protect.
#
# V6 is not prejudged by this. If MCP reads turn out to want a different tolerance, that is a V6
# measurement, and `KayaClient(timeout=…)` is already the seam it would land on: one session, one
# deadline, set where the session is built. What is refused is a per-call parameter, not a per-
# deployment one.

DEFAULT_CONNECT_TIMEOUT = 5.0
"""How long the client waits to *reach* kaya: DNS, the TCP handshake, the TLS handshake.

Short, and short on purpose. This is the phase that says whether kaya's front door is answering, and
it does not get slower because pandan is asleep behind it. A refused connection is instant either
way, but a blackholed one — wrong host, a VPN down, a firewall dropping SYNs — would otherwise hang
for the read budget below, and a CLI that sits there for forty seconds before admitting it cannot
reach the server is the fail-fast behaviour ADR 0003 asks for, thrown away in the one case where it
was easy to keep.

``write`` and ``pool`` take this budget too, for the reason ``split_timeout`` in
`app/auth/upstream.py` gives: `write` blocking past it is a broken socket rather than a busy server
(httpx charges it per write operation, not per upload, so V2b's note bodies do not need the read
budget), and `pool` is contention for a local connection slot, which has nothing to do with how
awake anything is."""

DEFAULT_READ_TIMEOUT = 40.0
"""How long the client waits for kaya's *answer* once the request is on the wire.

Generous on purpose, and the invariant above is what makes it a derived number rather than a
preference. A kaya request can sit behind a cold pandan introspection — measured at 21.8 s, PLAN
§Open risks, KAN-539 — which the backend now budgets 5 s to reach and 30 s to wait out. 35 s of
authentication plus 5 s for the request kaya was actually asked to serve is 40, and the margin is
generous against measurement: the whole warm path, round trip and mirror write included, is 387 ms.

**The cost of the number is smaller than it looks**, which is why fail-fast does not argue it down.
A pandan outage does not reach it: the backend gives up on the connect budget and Q9's `503` comes
back in about 5 s. An unreachable kaya does not reach it either — that is the connect budget
above. What is left is a kaya that accepted the connection and has not answered yet, and waiting is
the correct thing to do with one of those."""

DEFAULT_TIMEOUT = httpx.Timeout(
    connect=DEFAULT_CONNECT_TIMEOUT,
    read=DEFAULT_READ_TIMEOUT,
    write=DEFAULT_CONNECT_TIMEOUT,
    pool=DEFAULT_CONNECT_TIMEOUT,
)
"""The two budgets as httpx sees them, with no phase left to a default.

All four are named because ``httpx.Timeout`` hands back ``None`` for any phase omitted once one is
given, and ``None`` means *wait forever* — a phase nobody thought about is how one of these ends up
unbounded, which for a CLI is a process that never returns."""

NOTES_PATH = "/api/v1/notes"
MAX_PAGE = 200
"""The API's largest page (``app/api/paging.py``'s ``MAX_LIMIT``), what ``every_note`` asks for."""

QUERY_PARAM = "q"
"""``GET /api/v1/notes``'s search parameter (KAN-558, KAN-559). Named once so `list_notes` and its
tests spell it the same way the API's own query parameter does."""

NOTE_NOUN = "note"
NOTE_ENVELOPE = "notes"
"""The API's own list key (``{"notes": [...]}``), per PLAN §Implementation decisions."""

NOTE_PROSE_FIELDS = frozenset({"body"})
"""V2b's truncation allow-list for a note. ``body`` is the one unbounded ``TEXT`` column in
migration ``0001``; ``title`` and ``path`` are ``String(255)`` and ``String(1024)`` and are capped
by the schema, so truncating them would cut something a `422` already bounds."""

NOTE_LIST_COLUMNS = ("ref", "title", "path")
"""The default human row. Narrow deliberately: ADR 0005 says ``--fields`` *widens* it, and a row
that already showed everything would leave V2b's byte-identity pin with nothing to protect."""

RECENT_NOTES = 5
"""How many notes a bare `kaya` shows (KAN-549). See ``recent_notes`` for why there is a number here
at all; this is the argument for *five*.

It is an orientation, not a listing, and it is read in two places with opposite constraints. On a
terminal the whole invocation has to be one screen: three banner lines, a blank, the rows, a blank,
the footer, a blank and two ``help:`` lines is 13 lines at five rows, which fits the 24-line default
with the command that produced it still visible. For an agent it is the *first* call of a session,
and the one most likely to be made speculatively, so it is the read whose cost matters most —
measured at **174** `human` tokens, against 893 for the same invocation unsliced
(`scripts/measure_toon_delta.py`, 40 notes, ``o200k_base``).

Five rather than ten because the marginal row answers a question the caller has not asked yet: "what
was I doing?" is answered by the top of the list, and "what have I got?" is `note list`, which the
banner names. Ten is measured at 284 — **+63%** for five rows nobody asked for, on the cheapest and
most frequent read in the tool, to defer that command by one turn."""

NOTE_COLUMNS = ("ref", "title", "path", "created_at", "updated_at", "body")
"""A single note shows everything, ``body`` last — it is what the reader opened the note for.
``id`` is omitted: ADR 0008 says a note's identity is its ``ref``, and printing a second identifier
next to it invites a caller to store the wrong one."""

DELETED_KEY = "deleted"
NOTE_DELETED_COLUMNS = ("ref", DELETED_KEY)
"""What a `204` renders as. See ``delete_note`` for why it is a record rather than nothing."""

PURGED_KEY = "purged"
NOTE_PURGED_COLUMNS = ("ref", PURGED_KEY)
TRASH_SEGMENT = "/trash"
TRASHED_NOUN = "trashed note"
TRASH_COLUMNS = ("ref", "title", "path", "deleted_at")
"""KAY-139: the trash list's default human row: the note's, plus when it was trashed."""

OUTLINE_NOUN = "heading"
OUTLINE_ENVELOPE = "headings"
OUTLINE_COLUMNS = ("line", "level", "heading")
"""KAY-220: a note's heading map."""

TREE_NOUN = "entry"
TREE_ENVELOPE = "entries"
TREE_COLUMNS = ("path", "kind", "ref", "notes")
"""KAY-219: one level of the folder tree. A folder row has ``notes`` (its count), a note row
``ref``."""

LINKS_SEGMENT = "/links"
BACKLINKS_SEGMENT = "/backlinks"
MENTIONS_PATH = "/api/v1/mentions"
"""KAN-566's two sub-resources of a note, appended to ``_note_path``'s single encoded segment.

Written as suffixes rather than as two more path templates so that every ref-taking method still
goes through ``_note_path`` — the reason that helper exists is that a ref interpolated raw reaches a
*different endpoint* than the caller named, and a second URL builder here would be the first place
to forget it."""

LINK_NOUN = "link"
LINK_ENVELOPE = "links"
"""The API's own key for `/links` (``{"links": [...]}``), the same PLAN §Implementation decisions
shape ``notes`` has. ``noun`` and ``envelope_key`` together are what `aggregates.summary_line`
renders as ``1 link`` / ``3 links``, so neither needs any English written here."""

LINK_PROSE_FIELDS: frozenset[str] = frozenset()
"""**Empty, and argued rather than defaulted.** ADR 0005 makes truncation an allow-list of prose
fields and never a length heuristic, so the question is which of a link record's five fields is
unbounded ``TEXT``. None of them are. ``target_kind`` is ``String(16)`` and ``target_ref`` is
``String(255)`` in migration ``0003``; ``title`` and ``column`` are a pandan card's own bounded
columns, or a note's ``String(255)`` title. Cutting a title is what KAN-547 already refuses to do to
``note.title`` for exactly this reason — the schema bounds it, so a cut would only ever mangle a
value a `422` already caps.

It has a second, mechanical effect worth knowing about: `kaya_cli.__main__` skips resolving
``KAYA_MAX_TEXT_CHARS`` entirely for a payload with no prose fields, so a broken value in the config
file cannot lock a caller out of `kaya links`. That is inherited, not arranged — see the comment on
``text_limit`` there."""

LINK_COLUMNS = ("target_kind", "target_ref", "resolved_ref", "title", "column")
"""The default human row for `/links`: every key the payload has, in the API's own order.

The one payload in this package whose default row is **not** narrower than the record, and the
reason is that ADR 0005 §contract 2's argument for a narrow row does not apply. A note's row is
narrow because a note carries its whole ``body`` and showing it in a table would be unreadable; a
link record has five short fields and no prose at all, so a narrower row would hide the two things
a reader opened `kaya links` to see (did it resolve, and to what). ``--fields`` still narrows it,
uniformly, for every format."""

VERSIONS_SEGMENT = "/versions"
VERSION_NOUN = "version"
VERSION_ENVELOPE = "versions"
VERSION_COLUMNS = ("version", "created_at", "actor")
"""KAY-138: `note history`'s default row. ``body`` is a prose field and stays out of the row, like a
note list's, so a long history stays one line per version; ``--fields version,body`` asks for it."""
VERSION_PROSE_FIELDS = frozenset({"body"})
DIFF_NOUN = "diff"
DIFF_ENVELOPE = "diffs"
DIFF_COLUMNS = ("ref", "from", "to", "added", "removed", "diff")
DIFF_PROSE_FIELDS = frozenset({"diff"})

TITLE_FIELD = "title"
BODY_FIELD = "body"
PATH_FIELD = "path"
PRECONDITION_FIELD = "if_updated_at"
"""``NoteUpdate``'s field names, spelled once. These are wire keys — `backend/app/api/schemas.py`
fixes them and ``extra="forbid"`` makes a typo a `422` rather than a silently ignored write — so
they are named here rather than written inline at three call sites."""

CONTENT_FIELDS = (TITLE_FIELD, BODY_FIELD, PATH_FIELD)
"""The three columns a `PATCH` may write, in the order a refusal lists them."""

WORKSPACE_ID_FIELD = "workspace_id"

WORKSPACES_PATH = "/api/v1/workspaces"
WORKSPACE_NOUN = "workspace"
WORKSPACE_ENVELOPE = "workspaces"
WORKSPACE_COLUMNS = ("id", "name", "role", "created_at", "updated_at")
"""KAY-175: a workspace has no ref (ADR 0017), so ``id`` is its identity and leads the row. ``role``
is the *caller's* own role in it. Every field is short and bounded, so there are no prose fields."""
MEMBER_NOUN = "member"
MEMBER_ENVELOPE = "members"
MEMBER_COLUMNS = ("user_id", "email", "role", "created_at")
MEMBER_SEGMENT = "/members"
REMOVED_KEY = "removed"
"""What a `204` from the member route renders as, one record like ``delete_note``'s: a script reads
``.removed`` and a person sees a confirmation rather than silence."""

FORMAT_FIELD = "format"
"""KAN-1816 (contract of KAN-1814): the optional boolean on `PATCH /notes/{ref}`. True makes the
server format the body (the supplied one, else the stored one) and save once, under the same
`if_updated_at` guard. Omitted rather than sent as ``false`` when not asked for, so every existing
request is byte-identical."""
FORMAT_CHECK_SEGMENT = "/format-check"
FORMAT_CHECK_NOUN = "format check"
FORMAT_CHECK_ENVELOPE = "format_checks"
FORMAT_CHECK_COLUMNS = ("changed", "changed_lines")
"""ADR 0017's request field. On `create_note` it picks the container; on `PATCH` (its amendment)
it moves the note there, an explicit ``null`` meaning personal, so `update_note` sends it only when
a caller names ``workspace_id`` or ``personal``."""
ME_PATH = "/api/v1/me"
ACCOUNT_NOUN = "account"
ACCOUNT_ENVELOPE = "accounts"
ACCOUNT_COLUMNS = ("user_id", "email")

ATTACHMENT_NOUN = "attachment"
ATTACHMENT_ENVELOPE = "attachments"
ATTACHMENT_COLUMNS = ("id", "filename", "content_type", "size_bytes", "markdown")
ATTACHMENT_SAVED_COLUMNS = ("id", "filename", "size_bytes", "file")
ATTACHMENT_DELETED_COLUMNS = ("id", "deleted")
ATTACHMENTS_SEGMENT = "/attachments"
ATTACHMENTS_DIR = "_attachments"
"""KAY-233: where `export_all` puts files, `<vault>/_attachments/<ref>/<id>-<filename>`. One folder
per note ref, the id first so two files with one name never collide and import can map a file back
to the `/attachments/<id>` reference in the body. The leading underscore keeps it out of the way in
Obsidian, and `import_dir` never reads notes from it."""
ATTACHMENTS_IMPORTED_KEY = "attachments_imported"
ATTACHMENTS_FAILED_KEY = "attachments_failed"
"""KAY-229: a note's files, `/api/v1/notes/{ref}/attachments`. `markdown` is the reference to paste
into a body (an image or a link), built by the API so there is one writer of that string."""

EXPORT_NOUN = "export"
EXPORT_ENVELOPE = "exports"
"""R12's third noun, alongside ``note`` and ``link``. `note export` is a new **entity** kind for the
same reason `links` argues a link is not a note: what an export answers — which file did this write,
and where — is not a note's own shape, so widening ``NOTE_COLUMNS`` to fit it would put a column on
`note get` that only `note export` ever fills."""

EXPORT_COLUMNS = ("ref", "title", "path", "file")
"""The whole of what an export reports: which note, and which file it landed in. No prose fields —
the body went into the file, not onto the screen, which is the point of the verb."""

IMPORTED_FROM_REF_KEY = "imported_from_ref"
REF_REUSED_KEY = "ref_reused"
"""Two informational keys `import_note`/`import_dir` add to the created note's own record.
``imported_from_ref`` is the source file's own ``kaya_ref`` (or ``None`` for a file with none —
arbitrary markdown, per BREADBOARD.md's R12). ``ref_reused`` is whether the returned note's ``ref``
is that same value: ``True`` only when `claim_note` succeeded, ``False`` when it was refused (taken,
or not a ref this route accepts) or never attempted (no ``kaya_ref`` to try). They are extra keys on
an ordinary ``note`` entity, not a new noun, because the record this returns is a real note in every
other respect and `note get <ref>` on it behaves identically."""


def _container_filter(workspace_id: int | None, personal: bool) -> tuple[tuple[str, object], ...]:
    """``?workspace_id=`` for a list read: the id, ``personal``, or nothing at all. Naming both is
    a usage error here rather than a guess; the API owns what the value means (404 for a workspace
    the caller is not in)."""
    if workspace_id is not None and personal:
        raise UsageError("name a workspace or personal, not both", arg=WORKSPACE_ID_FIELD)
    if personal:
        return ((WORKSPACE_ID_FIELD, "personal"),)
    return ((WORKSPACE_ID_FIELD, workspace_id),) if workspace_id is not None else ()


class KayaClient:
    """A caller's session against one kaya deployment.

    The bearer is forwarded byte-for-byte and never parsed. ADR 0002 gives kaya no token format and
    no prefix logic — pandan still accepts pre-rebrand ``kanban_pat_…`` tokens, and a
    ``startswith`` guard here would be the same bug pandan ADR 0018 had to correct, one layer out.
    """

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: httpx.Timeout | float = DEFAULT_TIMEOUT,
        client: httpx.Client | None = None,
        refresher: Callable[[str], str | None] | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        # ADR 0016 (KAY-172): given the access token that just earned a `401 invalid_token`, returns
        # a replacement or `None`. Only `config.open_client` passes one, and only for a token read
        # from the config file; the hosted MCP's per-request bearer and a `KAYA_TOKEN` never do.
        self._refresher = refresher
        # `timeout` configures the client this builds; it does **not** apply to one passed in,
        # which arrives carrying its own. Only tests pass `client`, and they pass a MockTransport
        # that never blocks — but the asymmetry is easy to misread, so: if you inject a client,
        # set its timeout on the client. (Same warning, same reason, as `app/auth/upstream.py`.)
        #
        # A plain float is still accepted and still means one deadline for every phase, which is
        # what a caller who wants one number gets. It is not the default because the default has to
        # satisfy the invariant above, and one number cannot: long enough to outlast a cold
        # authentication is far too long to spend discovering that nothing is listening.
        self._client = client if client is not None else httpx.Client(timeout=timeout)
        self._owns_client = client is None

    # ---------------------------------------------------------------- verbs

    def list_notes(
        self,
        q: str | None = None,
        *,
        workspace_id: int | None = None,
        personal: bool = False,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> Payload:
        """Every note the caller owns, newest first — or, with ``q``, the ones that match it.

        ``GET /api/v1/notes`` orders by ``updated_at DESC, id DESC`` with no ``q``, and by
        ``ts_rank DESC, id DESC`` with one (`app/auth/authorization.py`::``notes_matching``,
        KAN-558). Both orders are the API's; re-sorting client-side would be a second opinion about
        ordering that only one of the two adapters could stay consistent with.

        **``q`` is forwarded verbatim, the same opaque-string treatment ``if_updated_at`` gets.**
        ``None`` means "no search" and adds no query parameter at all — the exact request
        `list_notes()` always made, so an absent `--q` changes nothing about a plain `note list`.
        A non-``None`` value is sent as ``?q=`` even when it is empty or all whitespace: this client
        does not strip it, guess at it, or refuse it client-side, because `app/api/search.py` is the
        one place that decision is made and it is a `400 empty_search_query` there — the same
        argument ADR 0008 makes about a ref, applied to a search term. `ApiError` carries that
        refusal to the caller unchanged, and it inherits exit `2` from `EXIT_FOR_STATUS` with
        nothing here or in `kaya-cli` keyed on the code string.

        The response is the same ``NoteList`` shape either way — no ``rank`` key, nothing to
        distinguish a search from a list except the notes it returned — so this method needs no
        second envelope and no second set of columns.

        **Paged since KAY-140.** The API returns one page (default 50, max 200) and a
        ``next_cursor``; this method returns exactly that page, with the cursor on the payload.
        ``cursor`` and ``limit`` are forwarded verbatim and only when given, so a plain call is
        still the byte-identical request. The cursor is bound to ``q`` server-side, so pass the same
        ``q`` with it. Callers that need *every* note use ``every_note``.

        ``workspace_id`` or ``personal=True`` (KAY-175) narrows to one container, sent as
        ``?workspace_id=<id>|personal``; neither (the default) adds nothing, so the request is the
        one it always was. The cursor is bound to the filter too, so pass the same one with it.
        """
        params = {
            name: value
            for name, value in (
                (QUERY_PARAM, q),
                *_container_filter(workspace_id, personal),
                ("cursor", cursor),
                ("limit", limit),
            )
            if value is not None
        }
        path = f"{NOTES_PATH}?{urlencode(params)}" if params else NOTES_PATH
        body = self._request("GET", path)
        return Payload.collection(
            noun=NOTE_NOUN,
            envelope_key=NOTE_ENVELOPE,
            records=body.get(NOTE_ENVELOPE, []),
            columns=NOTE_LIST_COLUMNS,
            prose_fields=NOTE_PROSE_FIELDS,
        ).with_next_cursor(body.get("next_cursor"))

    def every_note(
        self, q: str | None = None, *, workspace_id: int | None = None, personal: bool = False
    ) -> list[Record]:
        """Every note, by following ``next_cursor`` in pages of ``MAX_PAGE``: for the callers whose
        job is the whole corpus (``export_all``, ``note_tree``), not for a human or agent read."""
        notes: list[Record] = []
        cursor = None
        while True:
            page = self.list_notes(
                q, workspace_id=workspace_id, personal=personal, cursor=cursor, limit=MAX_PAGE
            )
            notes.extend(page.records)
            cursor = page.next_cursor
            if cursor is None:
                return notes

    def note_tree(
        self, path: str | None = None, *, workspace_id: int | None = None, personal: bool = False
    ) -> Payload:
        """One level of the folder tree (KAY-219): the folders directly under ``path`` (root when
        omitted) with their note counts, then the notes filed there. Computed here from the note
        list, since a folder is only a view of ``note.path`` (ADR 0008) and no endpoint exists."""
        notes = self.every_note(workspace_id=workspace_id, personal=personal)
        return Payload.collection(
            noun=TREE_NOUN,
            envelope_key=TREE_ENVELOPE,
            records=one_level(notes, path),
            columns=TREE_COLUMNS,
        )

    def recent_notes(self, limit: int = RECENT_NOTES) -> Payload:
        """The caller's most recently updated notes, at most ``limit`` of them — bare `kaya`.

        A **named method rather than a ``limit`` parameter on ``list_notes``**, because the two are
        different questions. `note list` answers "what have I got?" and its answer has to be
        complete; a bare invocation answers "what was I doing?" and five rows are the answer. Making
        it a parameter would mean every caller of ``list_notes`` deciding a number, and the obvious
        default for that number is "all", which is the wall SLICES §V2b's "recent" exists to avoid.

        Asks for one page of exactly ``limit`` rows (KAY-140), so the cost is the display's too.
        The cursor is dropped: a bare `kaya` overview has no "next page".

        The order is the API's — ``updated_at DESC, id DESC`` — so "recent" is the server's opinion
        and not a second sort. ``limit`` is a parameter with a default rather than a constant read
        inside, so a test can drive the boundary without monkeypatching a module attribute.
        """
        return self.list_notes(limit=max(limit, 1)).limited_to(limit).with_next_cursor(None)

    def get_note(self, ref: str, *, section: str | None = None) -> Payload:
        """One note, addressed as ``NOTE-12``, ``note-12`` or bare ``12``.

        ``section`` (KAY-220) narrows ``body`` to that heading's section (heading line included),
        cut here from the one note this reads. An unknown heading is a ``UsageError``.

        The identifier reaches the API **unchanged in meaning**. ADR 0008 puts every spelling of a
        ref through one resolver in `backend/app/api/refs.py`, so a missing note is the same `404`
        byte for byte whichever spelling asked for it. Normalising here would be a second resolver,
        and the first thing a second resolver does is disagree — ``#NOTE-12`` is a `400` from the
        API and would become a silent success from a client that "helpfully" stripped the ``#``.

        **Which is why the ref is percent-encoded as one path segment** (KAN-541) — see
        ``_note_path``, which every ref-taking method shares so that KAN-551's three new ones
        inherited the fix instead of re-deriving it.
        """
        body = self._request("GET", self._note_path(ref))
        if section is not None:
            body = {**body, "body": sections.read_section(ref, body.get("body", ""), section)}
        return self._note(body)

    def note_outline(self, ref: str) -> Payload:
        """The heading map of one note (KAY-220): ``level``, ``heading`` and ``line`` per heading,
        so a caller can read one section with ``get_note(section=...)`` instead of the page."""
        body = self._request("GET", self._note_path(ref))
        records = [
            {"line": h.line, "level": h.level, "heading": h.text}
            for h in sections.outline(body.get("body", ""))
        ]
        return Payload.collection(
            noun=OUTLINE_NOUN,
            envelope_key=OUTLINE_ENVELOPE,
            records=records,
            columns=OUTLINE_COLUMNS,
        )

    def edit_section(
        self,
        ref: str,
        section: str,
        text: str,
        *,
        if_updated_at: str | None = None,
        format: bool = False,  # noqa: A002 - the wire field's own name
    ) -> Payload:
        """Replace one section's content (its heading stays): a read, then one body ``PATCH``."""
        return self._edit_body(
            ref,
            lambda body: sections.replace_section(ref, body, section, text),
            if_updated_at,
            format,
        )

    def append_to_note(
        self,
        ref: str,
        text: str,
        *,
        section: str | None = None,
        if_updated_at: str | None = None,
        format: bool = False,  # noqa: A002 - the wire field's own name
    ) -> Payload:
        """Append ``text`` to the end of a section, or of the note when ``section`` is ``None``."""
        return self._edit_body(
            ref,
            lambda body: sections.append_to_section(ref, body, section, text),
            if_updated_at,
            format,
        )

    def _edit_body(
        self,
        ref: str,
        change: Callable[[str], str],
        if_updated_at: str | None,
        format: bool,  # noqa: A002 - the wire field's own name
    ) -> Payload:
        """A read-modify-write of the body (KAY-220). Unlike ``update_note`` this *does* fetch the
        precondition: the new body is derived from what was just read, so it is only correct against
        that version. The caller's own ``if_updated_at`` wins when given (a stale one is the usual
        ADR 0009 `409`); otherwise the read's ``updated_at`` closes the read-to-write window."""
        current = self._request("GET", self._note_path(ref))
        guard = if_updated_at if if_updated_at is not None else current.get("updated_at")
        return self.update_note(
            ref, body=change(current.get("body", "")), if_updated_at=guard, format=format
        )

    def create_note(
        self,
        title: str,
        *,
        body: str | None = None,
        path: str | None = None,
        workspace_id: int | None = None,
        format_hint: bool = False,
    ) -> Payload:
        """``POST /api/v1/notes``. The note comes back whole, with the ref Postgres allocated.

        ``title`` is positional because ``NoteCreate`` requires it; ``body`` and ``path`` default to
        ``None`` **and are then omitted from the request** rather than sent as ``""``. That is not
        the same thing: the columns' server defaults are already ``""``, so omitting them lets the
        database say what an unset field is, and it keeps this method's request byte-identical to
        the minimal ``{"title": "…"}`` that `test_migration_0001` says is a complete creation.

        ``workspace_id`` (ADR 0017) follows the identical omit-rather-than-null rule: ``None`` means
        "a personal note", the same meaning the column's own default carries, so a caller who never
        mentions a workspace sends the exact request they always sent. The API is the one place
        membership and role are checked (`403` for a workspace the caller cannot write in); this
        method does not pre-validate, the same "the schema shapes, it does not authorize" line
        `NoteCreate`'s own docstring draws.

        The response is a `201` carrying the full note plus a ``Location`` header. The header is
        ignored on purpose: it holds ``/api/v1/notes/NOTE-12``, which is the ``ref`` the body
        already carries, and a client that read identity out of a header would have a second way to
        learn a note's name (ADR 0008 allows one).
        """
        content = self._content(title, body, path)
        if workspace_id is not None:
            content[WORKSPACE_ID_FIELD] = workspace_id
        saved = self._note(self._request("POST", NOTES_PATH, content))
        return self._with_format_hint(saved, enabled=format_hint and bool(body))

    def update_note(
        self,
        ref: str,
        *,
        title: str | None = None,
        body: str | None = None,
        path: str | None = None,
        workspace_id: int | None = None,
        personal: bool = False,
        if_updated_at: str | None = None,
        format: bool = False,  # noqa: A002 - the wire field's own name (KAN-1814)
        format_hint: bool = False,
    ) -> Payload:
        """``PATCH /api/v1/notes/{ref}``. Omitted fields are left alone; the note comes back whole.

        ``workspace_id`` moves the note into that workspace and ``personal=True`` back to the
        caller's personal space (ADR 0017's amendment: `MANAGE` on the source, `WRITE` on the
        destination, enforced by the API). Both at once is a ``UsageError``. Neither is the default
        and sends no container at all.

        **``format=True`` (KAN-1816) is explicit and never implied.** The server formats the body
        (the one supplied, or the stored one) and saves once under the same guard. Without it a
        write is stored exactly as sent. With ``format_hint=True`` (the adapters pass it; a bare
        client call and `import` do not, so they stay one request) a body-carrying write is followed
        by one read-only probe, and when the saved body *would* change under format the returned
        payload carries a hint (`Payload.format_changed_lines`).

        **``if_updated_at`` is ADR 0009's precondition and it is opt-in, by specification.** Omit it
        and the write is a plain last-write-wins overwrite — that is the route's documented
        behaviour, not a gap this client should paper over. Send the ``updated_at`` you read and a
        note that has moved on is a `409` carrying ``attempted`` and ``stored``, two whole notes,
        which reach an adapter unflattened through ``ApiError.payload``.

        **It is a ``str``, and nothing here parses it.** The comparison on the server is exact to
        the microsecond (`app/api/concurrency.py`), so any datetime object this client built and
        re-serialized would be one more place a microsecond could be lost — and a token that loses
        one refuses *every* correct write while passing any test written against a round-numbered
        timestamp. The caller echoes back the string the API gave it and this method forwards it,
        which is the only arrangement with no format in the middle to get wrong. A malformed value
        is a `422` from ``AwareDatetime``, naming the field.

        **What this client will not do is fetch the precondition itself.** A read-before-write here
        would look safer and would in fact disable the guarantee: the token would then name a
        version this process read microseconds ago rather than the version the *caller's edit was
        based on*, so the `409` would fire only on a race inside that window and never on the case
        ADR 0009 exists for — a human or an agent editing a note somebody else changed an hour ago.
        """
        changes = self._content(title, body, path, required=False)
        if workspace_id is not None and personal:
            raise UsageError("name a workspace or personal, not both", arg=WORKSPACE_ID_FIELD)
        moving = workspace_id is not None or personal
        if moving:
            changes[WORKSPACE_ID_FIELD] = workspace_id
        if not changes and not format:
            raise UsageError(
                f"nothing to change — name at least one of {', '.join(CONTENT_FIELDS)}",
                arg=NOTE_NOUN,
            )
        if format:
            changes[FORMAT_FIELD] = True
        if if_updated_at is not None:
            changes[PRECONDITION_FIELD] = if_updated_at
        saved = self._note(self._request("PATCH", self._note_path(ref), changes))
        if format:
            return saved  # just formatted: nothing left to suggest
        return self._with_format_hint(saved, enabled=format_hint and bool(body), ref=ref)

    def format_note(
        self, ref: str, *, check: bool = False, if_updated_at: str | None = None
    ) -> Payload:
        """``kaya note format``: format a note's body, or with ``check`` only say what would change.

        **No endpoint of its own** (ADR 0008's `move` pattern): the write is `update_note` with
        ``format=True`` — the same `PATCH`, the same guard, one save — so there is nothing for a
        second route to "back". ``check`` is the read-only twin: `GET .../format-check`, which
        answers ``{"changed", "changed_lines"}`` and writes nothing, so it takes no precondition
        (offering one would promise a guarantee a read cannot give) and passing both is a usage
        error rather than a silently ignored flag.
        """
        if check:
            if if_updated_at is not None:
                raise UsageError(
                    "--check writes nothing, so it takes no precondition", arg=PRECONDITION_FIELD
                )
            return self._format_check_payload(self._request("GET", self._format_check_path(ref)))
        return self.update_note(ref, if_updated_at=if_updated_at, format=True)

    def _format_check_path(self, ref: str) -> str:
        return f"{self._note_path(ref)}{FORMAT_CHECK_SEGMENT}"

    @staticmethod
    def _format_check_payload(record: Any) -> Payload:
        return Payload.entity(
            noun=FORMAT_CHECK_NOUN,
            envelope_key=FORMAT_CHECK_ENVELOPE,
            record=record,
            columns=FORMAT_CHECK_COLUMNS,
        )

    def _with_format_hint(
        self, saved: Payload, *, enabled: bool, ref: str | None = None
    ) -> Payload:
        """Flag ``saved`` when its stored body would change under format (KAN-1816).

        Probes only when this write carried a non-empty body — a title/path-only edit has not
        authored anything new, and an empty body has nothing to format — so the common write pays
        no extra request. **A failed probe is silence, never an error** (ADR 0003's soft-failure
        spirit): the note is already saved, an older server with no `format-check` route answers
        404, and a hint is advice. The probe goes to the ref the server returned, so it names the
        note just written whichever spelling the caller used.
        """
        if not enabled:
            return saved
        try:
            target = str(saved.record.get("ref") or ref)
            verdict = self._request("GET", self._format_check_path(target))
        except (ApiError, TransportError):
            return saved
        if not isinstance(verdict, dict) or not verdict.get("changed"):
            return saved
        lines = verdict.get("changed_lines")
        if not isinstance(lines, int) or isinstance(lines, bool) or lines < 1:
            return saved
        return saved.with_format_hint(lines)

    def move_note(
        self,
        ref: str,
        path: str | None = None,
        *,
        workspace_id: int | None = None,
        personal: bool = False,
    ) -> Payload:
        """Move a note to ``path``. **The same request ``update_note`` makes**, deliberately.

        ADR 0008: moving a note *is* a `PATCH` to one column, with no link rewriting and no separate
        endpoint, "because there is no separate operation". So this is sugar, and the sugar is
        written as delegation rather than as a second ``_request`` call — which is the whole reason
        it is safe to publish a `move` verb at all. The risk a named verb carries is that its
        existence suggests a named route, and the next person adds ``POST /notes/{ref}/move`` to
        "back it properly"; a one-line delegation is the cheapest available argument that there is
        nothing to back. ``tests/test_client.py`` pins that `move` and `edit --path` put identical
        bytes on the wire, so the day they diverge is a red test rather than a discovery.

        **No precondition parameter**, and that is a decision rather than an omission. ADR 0009
        guards a write only when it touches ``body`` (``NoteUpdate.guards_the_body``), so a
        precondition on a path-only write is *accepted and ignored* by the API by design. Offering
        one here would be offering a flag that silently does nothing, which is worse than not
        offering it: a caller who sent it would believe they had a guarantee they do not have.
        """
        return self.update_note(ref, path=path, workspace_id=workspace_id, personal=personal)

    def delete_note(self, ref: str) -> Payload:
        """``DELETE /api/v1/notes/{ref}``: **moves the note to the trash** since KAY-139
        (``restore_note`` undoes it, ``purge_note`` is the permanent one). A `204` with no body,
        rendered as a definitive record.

        The route answers "nothing left to describe", and an adapter that printed nothing would be
        emitting the empty string — indistinguishable from a crashed pipe, which is the same
        argument `serialization._rows` makes for ``no notes`` and the reason exiting `0` in silence
        is not an option. So the payload is one record, ``{"ref": …, "deleted": true}``: a person
        sees a confirmation and a script reads ``.deleted``.

        ``ref`` is **the identifier the caller addressed**, not a canonical one, because a `204`
        carries nothing to canonicalise from and a second request to find out would be a request
        made only so the output could look tidier. ADR 0008's round-trip rule still holds — ``12``
        and ``note-12`` are both accepted back by the one resolver — and a caller who wants the
        canonical spelling had it in the `get` that preceded the delete.
        """
        self._request("DELETE", self._note_path(ref))
        return Payload.entity(
            noun=NOTE_NOUN,
            envelope_key=NOTE_ENVELOPE,
            record={"ref": ref, DELETED_KEY: True},
            columns=NOTE_DELETED_COLUMNS,
            prose_fields=NOTE_PROSE_FIELDS,
        )

    def list_trash(
        self,
        *,
        workspace_id: int | None = None,
        personal: bool = False,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> Payload:
        """``GET /api/v1/notes/trash``: one page of trashed notes, newest-trashed first, with
        ``deleted_at`` in the row. Paged exactly like ``list_notes`` (``next_cursor`` on the
        payload). The noun is ``trashed note`` so ``hints`` (keyed on ``note``) offers nothing: a
        trashed note cannot be ``note get``-ed. ``workspace_id``/``personal`` narrow it as on
        ``list_notes``."""
        pairs = (*_container_filter(workspace_id, personal), ("cursor", cursor), ("limit", limit))
        params = {name: value for name, value in pairs if value is not None}
        path = f"{NOTES_PATH}{TRASH_SEGMENT}" + (f"?{urlencode(params)}" if params else "")
        body = self._request("GET", path)
        return Payload.collection(
            noun=TRASHED_NOUN,
            envelope_key=NOTE_ENVELOPE,
            records=body.get(NOTE_ENVELOPE, []),
            columns=TRASH_COLUMNS,
            prose_fields=NOTE_PROSE_FIELDS,
        ).with_next_cursor(body.get("next_cursor"))

    def restore_note(self, ref: str) -> Payload:
        """``POST /api/v1/notes/{ref}/restore``: the note comes back whole, as it was (same ref,
        ``updated_at`` and history)."""
        return self._note(self._request("POST", f"{self._note_path(ref)}/restore"))

    def purge_note(self, ref: str) -> Payload:
        """``DELETE /api/v1/notes/{ref}/purge``: permanent, and the API refuses a note that is not
        in the trash (`409`). Rendered like ``delete_note``: a record, not silence."""
        self._request("DELETE", f"{self._note_path(ref)}/purge")
        return Payload.entity(
            noun=NOTE_NOUN,
            envelope_key=NOTE_ENVELOPE,
            record={"ref": ref, PURGED_KEY: True},
            columns=NOTE_PURGED_COLUMNS,
            prose_fields=NOTE_PROSE_FIELDS,
        )

    def links(self, ref: str) -> Payload:
        """``GET /api/v1/notes/{ref}/links`` — the wikilinks in this note's body, resolved.

        A **collection of links**, not of notes: the records are edges, one per distinct ``[[...]]``
        the body contains, each carrying what it points at (``resolved_ref``, ``title``, ``column``)
        or three ``null``s when nothing could resolve it. Q26 makes the unresolved case a rendering
        rather than an error, so there is no failure here for a caller to branch on — an outage and
        a ticket that does not exist arrive identically, which is ADR 0003's degrade-to-unresolved
        posture reaching the output layer intact.

        **The order is the API's** (``target_kind``, then ``target_ref``) and this method does not
        re-sort. The backend's own docstring explains why it cannot be insertion order — the
        reconciler builds its inserts from a ``set``, and Python randomises string hashing per
        process — so a client-side sort would be a second opinion about a decision made where the
        rows are, and only one of the two adapters could stay consistent with it.

        **No hints are registered for this payload, deliberately** (`hints.py` predicted exactly
        this, by name). A links row's ``resolved_ref`` is a ``NOTE-n`` only for the NOTE-kind rows,
        so ``note get <ref>`` would be advice that applies to some rows and not others, and
        ``backlinks <ref>`` restates the sibling of the command the caller just typed. An unknown
        ``(kind, noun)`` emits nothing, which is the behaviour that keeps a new envelope silent
        instead of wrong.
        """
        body = self._request("GET", f"{self._note_path(ref)}{LINKS_SEGMENT}")
        return Payload.collection(
            noun=LINK_NOUN,
            envelope_key=LINK_ENVELOPE,
            records=body.get(LINK_ENVELOPE, []),
            columns=LINK_COLUMNS,
            prose_fields=LINK_PROSE_FIELDS,
        )

    def backlinks(self, ref: str) -> Payload:
        """``GET /api/v1/notes/{ref}/backlinks`` — the notes whose body links to this one.

        **A collection of *notes*, with the note noun, the note columns and the note prose fields**,
        because that is what the API returns: `/backlinks` answers with the very same ``NoteList`` a
        plain `note list` does. So this method is `list_notes` at a different URL, and that identity
        is the point rather than a coincidence — ``--fields ref,title``, ``--full``, the ``{"count":
        n}`` aggregate and the two ``help:`` templates all arrive with nothing added anywhere, and
        V6's MCP server gets them for free (ADR 0004).

        The alternative — a link-shaped record naming which edge pointed here — would have cost a
        second noun, a second column set and a second hint row to publish a fact the caller can
        already read off the notes. Nothing has asked for it; SLICES §V5's own wording is "lists
        every note linking to it", and KAN-568's panel lists notes.

        **This read never touches pandan**, and that is the card's headline sentence rather than an
        implementation note: "which notes mention this one" is a join over two of kaya's own tables,
        so it is answerable with pandan stopped and a cold cache. Nothing in this method could
        change that — it makes one request to kaya — which is exactly why the guarantee is asserted
        in `backend/tests/integration/test_note_links_api.py` against the route, where an upstream
        call could actually be added.

        The order is the API's ``updated_at DESC, id DESC``, the same one `list_notes` documents.
        """
        body = self._request("GET", f"{self._note_path(ref)}{BACKLINKS_SEGMENT}")
        return Payload.collection(
            noun=NOTE_NOUN,
            envelope_key=NOTE_ENVELOPE,
            records=body.get(NOTE_ENVELOPE, []),
            columns=NOTE_LIST_COLUMNS,
            prose_fields=NOTE_PROSE_FIELDS,
        )

    def mentions(self, target: str) -> Payload:
        """``GET /api/v1/mentions/{target}`` — the notes whose body cites a Pandan card or epic
        (``KAN-12``, ``EPIC-3``; KAY-217, ADR 0021).

        A note collection like ``backlinks``, answered from kaya's own tables with no pandan call.
        ``target`` is sent as one encoded path segment and judged by the API (``422
        invalid_card_ref``), so there is still exactly one parser of what a card ref is.
        """
        body = self._request("GET", f"{MENTIONS_PATH}/{quote(target, safe='')}")
        return Payload.collection(
            noun=NOTE_NOUN,
            envelope_key=NOTE_ENVELOPE,
            records=body.get(NOTE_ENVELOPE, []),
            columns=NOTE_LIST_COLUMNS,
            prose_fields=NOTE_PROSE_FIELDS,
        )

    def history(self, ref: str) -> Payload:
        """``GET /api/v1/notes/{ref}/versions`` — every version of a note's body, newest first.

        Each record carries an oldest-first ordinal ``version``, who made it (``actor``, one line:
        the account and, when a token did it, the token's name and its non-secret prefix, or
        "before tracking" for a version cut before actors were recorded) and the ``body``.
        """
        records = self._versions(ref)
        return Payload.collection(
            noun=VERSION_NOUN,
            envelope_key=VERSION_ENVELOPE,
            records=number_versions(records),
            columns=VERSION_COLUMNS,
            prose_fields=VERSION_PROSE_FIELDS,
        )

    def diff_versions(
        self, ref: str, from_version: int | None = None, to_version: int | None = None
    ) -> Payload:
        """A unified diff between two versions of a note, by ordinal (see ``history.py``).

        Default: the previous version against the latest. Only ``from_version`` given: that one
        against the latest. Computed here from the two bodies the versions list already carries, so
        there is no endpoint behind it and nothing is written.
        """
        numbered = number_versions(self._versions(ref))
        latest = numbered[0]["version"] if numbered else 0
        to_n = latest if to_version is None else to_version
        from_n = to_n - 1 if from_version is None else from_version
        by_number = {record["version"]: record for record in numbered}
        for label, number in (("from", from_n), ("to", to_n)):
            if number not in by_number:
                raise UsageError(
                    f"{ref} has no version {number} (it has {latest}); run `kaya note history`",
                    arg=label,
                )
        old, new = by_number[from_n], by_number[to_n]
        text, added, removed = unified_diff(
            old["body"], new["body"], old_label=f"{ref} v{from_n}", new_label=f"{ref} v{to_n}"
        )
        return Payload.entity(
            noun=DIFF_NOUN,
            envelope_key=DIFF_ENVELOPE,
            record={
                "ref": ref,
                "from": from_n,
                "to": to_n,
                "added": added,
                "removed": removed,
                "diff": text,
            },
            columns=DIFF_COLUMNS,
            prose_fields=DIFF_PROSE_FIELDS,
        )

    def restore_version(
        self, ref: str, version: int, *, if_updated_at: str | None = None
    ) -> Payload:
        """Put an earlier body back (KAY-221): ``update_note(body=<that version's body>)``, so the
        server records the restore as a *new* version and history stays append-only. ``version`` is
        ``note history``'s oldest-first ordinal. The title and path are not versioned and are left
        alone. ``if_updated_at`` is ADR 0009's opt-in guard, as on any body write."""
        by_number = {r["version"]: r for r in number_versions(self._versions(ref))}
        if version not in by_number:
            raise UsageError(
                f"{ref} has no version {version} (it has {len(by_number)}); "
                "run `kaya note history`",
                arg="version",
            )
        return self.update_note(
            ref, body=by_number[version]["body"], if_updated_at=if_updated_at
        )

    def _versions(self, ref: str) -> list[Any]:
        body = self._request("GET", f"{self._note_path(ref)}{VERSIONS_SEGMENT}")
        return list(body.get(VERSION_ENVELOPE, []))

    # ------------------------------------------------------------ attachments (KAY-229)

    def attach_file(self, ref: str, source: str | Path, *, name: str | None = None) -> Payload:
        """``POST /api/v1/notes/{ref}/attachments``: upload one file and report the markdown
        reference to put in the note (``kaya note edit --append`` does the putting; this never
        touches the body). The size cap, the type allowlist and the WRITE check are the API's."""
        path = Path(source)
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise UsageError(f"cannot read {path}: {exc.strerror}", arg="file") from exc
        content_type = mimetypes.guess_type(name or path.name)[0] or "application/octet-stream"
        record = self._request(
            "POST",
            self._attachments_path(ref),
            files={"file": (name or path.name, data, content_type)},
        )
        return self._attachment(record)

    def list_attachments(self, ref: str) -> Payload:
        """``GET /api/v1/notes/{ref}/attachments``: the note's files, oldest first."""
        records = self._request("GET", self._attachments_path(ref))
        return Payload.collection(
            noun=ATTACHMENT_NOUN,
            envelope_key=ATTACHMENT_ENVELOPE,
            records=records if isinstance(records, list) else [],
            columns=ATTACHMENT_COLUMNS,
        )

    def download_attachment(
        self, ref: str, attachment_id: int, destination: str | Path | None = None
    ) -> Payload:
        """``GET /api/v1/notes/{ref}/attachments/{id}``: the bytes into a file, named from the
        API's ``Content-Disposition`` unless ``destination`` says otherwise (never a path from the
        server: only its basename is used)."""
        response = self._request(
            "GET", f"{self._attachments_path(ref)}/{int(attachment_id)}", raw=True
        )
        target = (
            Path(destination)
            if destination is not None
            else Path(_disposition_name(response) or f"attachment-{int(attachment_id)}")
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(response.content)
        return Payload.entity(
            noun=ATTACHMENT_NOUN,
            envelope_key=ATTACHMENT_ENVELOPE,
            record={
                "id": int(attachment_id),
                "filename": target.name,
                "size_bytes": len(response.content),
                "file": str(target),
            },
            columns=ATTACHMENT_SAVED_COLUMNS,
        )

    def delete_attachment(self, ref: str, attachment_id: int) -> Payload:
        """``DELETE /api/v1/notes/{ref}/attachments/{id}``: the file, not the links to it."""
        self._request("DELETE", f"{self._attachments_path(ref)}/{int(attachment_id)}")
        return Payload.entity(
            noun=ATTACHMENT_NOUN,
            envelope_key=ATTACHMENT_ENVELOPE,
            record={"id": int(attachment_id), "deleted": True},
            columns=ATTACHMENT_DELETED_COLUMNS,
        )

    def _attachments_path(self, ref: str) -> str:
        return f"{self._note_path(ref)}{ATTACHMENTS_SEGMENT}"

    @staticmethod
    def _attachment(record: Any) -> Payload:
        return Payload.entity(
            noun=ATTACHMENT_NOUN,
            envelope_key=ATTACHMENT_ENVELOPE,
            record=record,
            columns=ATTACHMENT_COLUMNS,
        )

    # --------------------------------------------------------- export / import (R12)

    def export_note(self, ref: str, destination: str | Path | None = None) -> Payload:
        """Write one note to a file: YAML-ish front matter, then the body verbatim.

        ``GET /api/v1/notes/{ref}`` through the ordinary `get_note` path — no new route, per R12's
        fit-check, and the same ref-resolution guarantee every other verb gets (ADR 0008). What
        `frontmatter.compose_document` does with the response is this card's whole addition.

        ``destination`` defaults to ``<ref>.md`` in the current directory, using the **canonical**
        ref the API returned rather than whatever spelling ``ref`` was typed as (``12`` exports to
        ``NOTE-12.md``, not ``12.md``) — the closest a filename can get to the round-trip guarantee
        ADR 0008 makes about the ref itself.
        """
        note = dict(self.get_note(ref).record)
        target = Path(destination) if destination is not None else Path(f"{note['ref']}.md")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(compose_document(note), encoding="utf-8")
        return Payload.entity(
            noun=EXPORT_NOUN,
            envelope_key=EXPORT_ENVELOPE,
            record={
                "ref": note["ref"],
                "title": note["title"],
                "path": note["path"],
                "file": str(target),
            },
            columns=EXPORT_COLUMNS,
        )

    def export_all(self, directory: str | Path) -> Payload:
        """Every note the caller owns, one file per note at its ``path`` — an Obsidian-vault-
        compatible directory (BREADBOARD.md's R12 corpus export).

        ``list_notes()`` rather than a loop of ``get_note`` calls: the list route already returns
        the complete record, ``body`` included (`NoteList`'s own ``NoteRead`` items, not a
        summary), so there is no second request per note to make. The order it writes in is
        whatever `list_notes` returned — ``updated_at DESC, id DESC`` — which is irrelevant to a
        directory of files and not re-sorted for that reason.

        See `_vault_relative_path` for how a note's mutable, unconstrained ``path`` (ADR 0008: no
        uniqueness, no format) becomes a filesystem path that cannot escape ``directory``.
        """
        root = Path(directory)
        written = []
        for note in self.every_note():
            relative = _vault_relative_path(note)
            target = root.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(compose_document(note), encoding="utf-8")
            self._export_attachments(note, root)
            written.append(
                {
                    "ref": note["ref"],
                    "title": note["title"],
                    "path": note["path"],
                    "file": str(target),
                }
            )
        return Payload.collection(
            noun=EXPORT_NOUN,
            envelope_key=EXPORT_ENVELOPE,
            records=written,
            columns=EXPORT_COLUMNS,
        )

    def _export_attachments(self, note: dict[str, Any], root: Path) -> None:
        """Write the files of a note whose body references any into ``_attachments/<ref>/``.

        Only a body that mentions ``/attachments/`` costs the extra requests; a file nothing links
        to is not exported. The body itself stays verbatim (R12), so its references still name the
        API path, and `import_dir` maps them back through the ``<id>-`` file prefix."""
        if f"{ATTACHMENTS_SEGMENT}/" not in (note.get("body") or ""):
            return
        for row in self.list_attachments(note["ref"]).records:
            response = self._request(
                "GET", f"{self._attachments_path(note['ref'])}/{int(row['id'])}", raw=True
            )
            name = _safe_filename(row.get("filename")) or "attachment"
            target = root / ATTACHMENTS_DIR / note["ref"] / f"{int(row['id'])}-{name}"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(response.content)

    def claim_note(
        self,
        ref: str,
        *,
        title: str,
        body: str | None = None,
        path: str | None = None,
    ) -> Payload:
        """``PUT /api/v1/notes/{ref}`` — create a note at this specific, currently-free ref.

        KAN-1061's whole reason for existing: an import whose source file names a ``kaya_ref``
        nobody currently holds should get that exact ref back, not a fresh one (ADR 0008
        §Decision), and this is the request that does it. ``ref`` is passed through untouched,
        the same rule every ref-taking method here follows (ADR 0008) — the backend's own
        `parse_note_ref` decides whether it is well-formed, not this client.

        Raises ``ApiError`` on a `409` (the ref is already taken — by any owner, not only this
        caller) or a `400` (not a ref this route accepts, e.g. a bare integer — see
        `backend/app/api/note_claim.py`'s own docstring for why only the canonical spelling is
        allowed here). `_import_document` is the caller that turns both into a graceful fallback
        to `create_note`; nothing about this method's own contract treats either as anything but
        an ordinary refusal a caller could also see directly.
        """
        content = self._content(title, body, path)
        return self._note(self._request("PUT", self._note_path(ref), content))

    def import_note(self, source: str | Path) -> Payload:
        """Create a note from one file — kaya's own export shape, or arbitrary markdown.

        See `_import_document` for the decision between `claim_note` (the source file's own
        ``kaya_ref``, reused when free) and the ordinary `create_note` fallback (a fresh,
        server-minted ref). Either way this reaches `POST`/`PUT /api/v1/notes`, so KAN-563's
        wikilink reconciliation runs exactly the way it does for any other create — "nothing
        bespoke", per R12's own wording.

        A file that cannot be read or is not UTF-8 is a ``UsageError``, the same refusal
        `kaya_cli.parsing.resolve_body` gives ``--body-file`` for the same two failures, since this
        is the same kind of caller mistake in the same kind of argument.
        """
        path = Path(source)
        text = _read_text(path, arg=str(source))
        return self._import_document(text, fallback_title=path.stem, fallback_path="")

    def import_dir(self, directory: str | Path) -> Payload:
        """Create a note from every ``*.md`` file under ``directory``, recursively.

        **One request per file, in a fixed (sorted) order, and no batching.** A file naming
        ``[[Some Title]]`` before that title's own file has been walked yet gets an unresolved edge
        at its own creation — Q26's honest rendering, per ADR 0003 — and the backend's own
        ``resolve_pending_note_links`` (KAN-563) is what points it at the right note the moment
        that later file *is* created, in the same transaction as the file that finally supplies the
        title. That is already correct for *any* creation order, which is what lets this method be
        a plain loop rather than a two-pass walk that builds a graph first: the order only changes
        which notes look unresolved in between two files landing, never the end state once the
        whole directory has been walked.

        Each note's ``path`` becomes the file's own location relative to ``directory`` — the mirror
        of `export_all`'s ``_vault_relative_path``, so a corpus round-tripped through `export_all`
        and back through this method files every note exactly where it was.
        """
        root = Path(directory)
        if not root.is_dir():
            raise UsageError(f"{directory}: not a directory", arg=str(directory))

        created = []
        candidates = (
            p
            for p in root.rglob("*.md")
            if p.is_file() and p.relative_to(root).parts[0] != ATTACHMENTS_DIR
        )
        for file in sorted(candidates):
            text = _read_text(file, arg=str(file))
            fallback_path = file.relative_to(root).as_posix()
            payload = self._import_document(
                text, fallback_title=file.stem, fallback_path=fallback_path, vault=root
            )
            created.append(dict(payload.record))

        return Payload.collection(
            noun=NOTE_NOUN,
            envelope_key=NOTE_ENVELOPE,
            records=created,
            columns=NOTE_LIST_COLUMNS,
            prose_fields=NOTE_PROSE_FIELDS,
        )

    def _import_document(
        self, text: str, *, fallback_title: str, fallback_path: str, vault: Path | None = None
    ) -> Payload:
        """The shared half of `import_note` and `import_dir`: parse, claim-or-create, annotate.

        **The ref-preservation decision, in one place.** A file's ``kaya_ref`` — kaya's own export
        shape carries one, arbitrary markdown never does — is tried first through `claim_note`
        (``PUT``, KAN-1061). Two things send it to the ordinary `create_note` fallback instead: no
        ``kaya_ref`` at all (BREADBOARD.md's R12 "absent" case), or `claim_note` refusing — a `409`
        because somebody already holds it (the "taken" case), or a `400` because it does not parse
        as a claimable ref (e.g. a bare integer; `backend/app/api/note_claim.py` is deliberately
        narrower than every other ref-taking route). Any other failure — a `TransportError`, an
        unexpected status — is **not** swallowed here: a courtesy fallback is for "this ref cannot
        be honoured", not for "something else is wrong with this request", and hiding the second
        behind the first would turn a real outage into a silently different note.

        ``imported_from_ref`` is the file's own ``kaya_ref`` (``None`` for the absent case).
        ``ref_reused`` is ``True`` only when the returned note's ``ref`` actually matches it — a
        fact derived from the response, not asserted independently, so it cannot drift from what
        really happened. Comparison is case-insensitive: kaya's own export always writes the
        canonical spelling, but a hand-edited file's ``kaya_ref: note-12`` naming the same note as
        the claim actually created should still read as reused.

        Title, in order: the front matter's own ``title``, the body's first line if it is a
        markdown ``# heading``, the file's own name, or ``"Untitled"`` — the last resort a title
        that must be non-empty (`NoteCreate.title`) forces. Path: the front matter's own ``path``
        if the file carries kaya's shape, else ``fallback_path`` (empty for a standalone
        `import_note`, the file's own vault-relative location for `import_dir`). Body: verbatim,
        the same "no link rewriting" R12 headline `frontmatter.compose_document` already argues for
        — the wikilinks a body carries resolve on the server, at creation, the same as any other.
        """
        document = parse_document(text)
        original_ref = document.get(REF_KEY)
        title = (
            document.get(TITLE_KEY)
            or _title_from_body(document.body)
            or fallback_title
            or "Untitled"
        )
        path = document.get(PATH_KEY) or fallback_path

        created = None
        if original_ref:
            try:
                created = self.claim_note(
                    original_ref, title=title, body=document.body, path=path or None
                )
            except ApiError as exc:
                if exc.status not in (400, 409):
                    raise
                created = None

        if created is None:
            created = self.create_note(title, body=document.body, path=path or None)

        record = dict(created.record)
        if vault is not None and original_ref:
            self._import_attachments(record, original_ref.strip(), document.body, vault)
        record[IMPORTED_FROM_REF_KEY] = original_ref
        record[REF_REUSED_KEY] = bool(
            original_ref and str(record["ref"]).lower() == original_ref.strip().lower()
        )
        return Payload.entity(
            noun=NOTE_NOUN,
            envelope_key=NOTE_ENVELOPE,
            record=record,
            columns=NOTE_COLUMNS,
            prose_fields=NOTE_PROSE_FIELDS,
        )

    def _import_attachments(
        self, record: dict[str, Any], original_ref: str, body: str, vault: Path
    ) -> None:
        """Upload ``_attachments/<original_ref>/<id>-<name>`` files to the note just created, then
        point the body's ``/notes/<old ref>/attachments/<old id>`` references at the new ones.

        A file the API refuses (type, size) is counted in ``attachments_failed`` and its reference
        is left as it was; it does not stop the import. The body is only patched when at least one
        reference changed."""
        folder = vault / ATTACHMENTS_DIR / original_ref
        if not folder.is_dir():
            return
        new_ref = str(record["ref"])
        imported = failed = 0
        updated = body
        for file in sorted(folder.iterdir()):
            old_id, _, name = file.name.partition("-")
            if not file.is_file() or not old_id.isdigit() or not name:
                continue
            try:
                uploaded = self.attach_file(new_ref, file, name=name)
            except (ApiError, UsageError):
                failed += 1
                continue
            imported += 1
            updated = re.sub(
                rf"/notes/{re.escape(original_ref)}/attachments/{old_id}(?!\d)",
                f"/notes/{new_ref}/attachments/{uploaded.record['id']}",
                updated,
            )
        if imported and updated != body:
            record.update(self.update_note(new_ref, body=updated).record)
        if imported or failed:
            record[ATTACHMENTS_IMPORTED_KEY] = imported
            record[ATTACHMENTS_FAILED_KEY] = failed

    # ------------------------------------------------------------ workspaces (KAY-175, ADR 0017)

    def list_workspaces(self) -> Payload:
        """``GET /api/v1/workspaces``: the workspaces the caller belongs to, each with their role.

        The route answers a bare JSON array rather than an envelope, so the records are the body.
        """
        return self._workspaces(self._request("GET", WORKSPACES_PATH))

    def get_workspace(self, workspace_id: int) -> Payload:
        """``GET /api/v1/workspaces/{id}``. A non-member gets the API's `404`, not a `403`."""
        return self._workspace(self._request("GET", self._workspace_path(workspace_id)))

    def create_workspace(self, name: str) -> Payload:
        """``POST /api/v1/workspaces``: the caller becomes its first ``owner``."""
        return self._workspace(self._request("POST", WORKSPACES_PATH, {"name": name}))

    def delete_workspace(self, workspace_id: int) -> Payload:
        """``DELETE /api/v1/workspaces/{id}``: `409` while it still holds notes."""
        self._request("DELETE", self._workspace_path(workspace_id))
        return Payload.entity(
            noun=WORKSPACE_NOUN,
            envelope_key=WORKSPACE_ENVELOPE,
            record={"id": workspace_id, DELETED_KEY: True},
            columns=("id", DELETED_KEY),
        )

    def list_members(self, workspace_id: int) -> Payload:
        """``GET /api/v1/workspaces/{id}/members``."""
        return self._members(self._request("GET", self._members_path(workspace_id)))

    def add_member(
        self,
        workspace_id: int,
        role: str,
        *,
        email: str | None = None,
        user_id: str | None = None,
    ) -> Payload:
        """``POST .../members``. Exactly one of ``email`` and ``user_id``, as the API demands.

        Refused here as a ``UsageError`` rather than sent, because the API's own `422` for "both or
        neither" is the same answer a round trip later; the role is the API's to validate.
        """
        if (email is None) == (user_id is None):
            raise UsageError("give exactly one of an email and a user id", arg="email")
        who = {"email": email} if email is not None else {"user_id": user_id}
        return self._member(
            self._request("POST", self._members_path(workspace_id), {**who, "role": role})
        )

    def set_member_role(self, workspace_id: int, user_id: str, role: str) -> Payload:
        """``PATCH .../members/{user}``: `409` if it would demote the last owner."""
        return self._member(
            self._request("PATCH", self._member_path(workspace_id, user_id), {"role": role})
        )

    def whoami(self) -> Payload:
        """``GET /api/v1/me``: the caller's account id and email."""
        return Payload.entity(
            noun=ACCOUNT_NOUN,
            envelope_key=ACCOUNT_ENVELOPE,
            record=self._request("GET", ME_PATH),
            columns=ACCOUNT_COLUMNS,
        )

    def leave_workspace(self, workspace_id: int) -> Payload:
        """Remove the caller's own membership: ``whoami`` then ``remove_member``. The API answers
        `409` when the caller is the workspace's last owner, which is the refusal to surface."""
        me = self._request("GET", ME_PATH)
        return self.remove_member(workspace_id, str(me["user_id"]))

    def remove_member(self, workspace_id: int, user_id: str) -> Payload:
        """``DELETE .../members/{user}``. Anyone may remove themselves (leave, see
        ``leave_workspace``); another member needs the owner role."""
        self._request("DELETE", self._member_path(workspace_id, user_id))
        return Payload.entity(
            noun=MEMBER_NOUN,
            envelope_key=MEMBER_ENVELOPE,
            record={"workspace_id": workspace_id, "user_id": user_id, REMOVED_KEY: True},
            columns=("workspace_id", "user_id", REMOVED_KEY),
        )

    @staticmethod
    def _workspace_path(workspace_id: int) -> str:
        return f"{WORKSPACES_PATH}/{quote(str(workspace_id), safe='')}"

    def _members_path(self, workspace_id: int) -> str:
        return f"{self._workspace_path(workspace_id)}{MEMBER_SEGMENT}"

    def _member_path(self, workspace_id: int, user_id: str) -> str:
        return f"{self._members_path(workspace_id)}/{quote(user_id, safe='')}"

    @staticmethod
    def _workspaces(records: Any) -> Payload:
        return Payload.collection(
            noun=WORKSPACE_NOUN,
            envelope_key=WORKSPACE_ENVELOPE,
            records=records,
            columns=WORKSPACE_COLUMNS[:3],
        )

    @staticmethod
    def _workspace(record: Any) -> Payload:
        return Payload.entity(
            noun=WORKSPACE_NOUN,
            envelope_key=WORKSPACE_ENVELOPE,
            record=record,
            columns=WORKSPACE_COLUMNS,
        )

    @staticmethod
    def _members(records: Any) -> Payload:
        return Payload.collection(
            noun=MEMBER_NOUN,
            envelope_key=MEMBER_ENVELOPE,
            records=records,
            columns=MEMBER_COLUMNS[:3],
        )

    @staticmethod
    def _member(record: Any) -> Payload:
        return Payload.entity(
            noun=MEMBER_NOUN,
            envelope_key=MEMBER_ENVELOPE,
            record=record,
            columns=MEMBER_COLUMNS,
        )

    # ------------------------------------------------------------ note plumbing

    @staticmethod
    def _note_path(ref: str) -> str:
        """One note's URL, with the ref percent-encoded as **one path segment**.

        Every ref-taking method goes through here, which is the point. KAN-541 fixed this as a real
        defect on ``get_note``: interpolating a ref raw looks like passing it through and is not,
        because httpx parses the result as a URL — ``#NOTE-12`` became an empty segment plus a
        fragment that is never sent, ``12?q=x`` became a query string, ``a/b`` became two segments.
        Each reached a *different endpoint* than the caller named, so ADR 0008's `400` never
        happened. A fix living in one method would have been re-broken by the first of KAN-551's
        three new ref-taking methods to be written from memory.
        """
        return f"{NOTES_PATH}/{quote(ref, safe='')}"

    @staticmethod
    def _note(record: Any) -> Payload:
        """One note as the API returned it. Every single-note method's last line."""
        return Payload.entity(
            noun=NOTE_NOUN,
            envelope_key=NOTE_ENVELOPE,
            record=record,
            columns=NOTE_COLUMNS,
            prose_fields=NOTE_PROSE_FIELDS,
        )

    @staticmethod
    def _content(
        title: str | None,
        body: str | None,
        path: str | None,
        *,
        required: bool = True,
    ) -> dict[str, Any]:
        """The content fields that were actually supplied, as a request body.

        **``None`` means "not sent" and is dropped; ``""`` means "clear this" and is kept.** That is
        the distinction `NoteUpdate` is built around — a partial update where a client that forgets
        a field must not silently blank 3,000 words — and it survives only if the absent value never
        reaches the JSON. Sending ``null`` instead would be a `422`: the schema refuses an explicit
        null rather than reading it as either meaning.

        ``required`` is the one difference between the two writers. ``NoteCreate`` needs a title, so
        a ``create`` passes it positionally and it is always present; a ``PATCH`` may name any
        subset, and ``update_note`` refuses the empty one itself so the message can say what to do.
        """
        supplied = {TITLE_FIELD: title, BODY_FIELD: body, PATH_FIELD: path}
        content = {name: value for name, value in supplied.items() if value is not None}
        if required and TITLE_FIELD not in content:
            raise UsageError(f"a {NOTE_NOUN} needs a {TITLE_FIELD}", arg=TITLE_FIELD)
        return content

    # ------------------------------------------------------------- transport

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        files: dict[str, Any] | None = None,
        raw: bool = False,
    ) -> Any:
        """One request, one place. Every failure leaves here as a ``KayaError``.

        **This is the seam KAN-666's fallback would use.** If splitting the backend's introspection
        timeout by phase turns out not to be enough, retry-with-backoff wraps this method — one
        call site, one place to bound the attempts, and ``TransportError`` is already the only thing
        a retry would be retrying. Do not scatter retries into the verbs above. Note that a retry
        arriving here after KAN-551 would be retrying **writes** as well as reads, and `POST
        /notes` is not idempotent: that is a constraint on the fallback, recorded where it would be
        written rather than discovered by a duplicated note.

        ``body`` is serialized as JSON when given and omitted entirely when ``None`` — httpx sends
        no entity body for ``json=None``, which is what keeps a `GET` a `GET`. It is never logged
        and never put in an exception message; the same rule as the bearer, for the weaker but real
        reason that a note body is the user's prose.
        """
        response = self._send(method, path, body, files)

        # ADR 0016: a short-lived token expired. Renew once and replay. Safe for a write, unlike a
        # retry after a timeout: a `401` is refused before the route runs, so nothing was done the
        # first time. `invalid_token` only: `authentication_required` means no credential was sent
        # at all, and no refresh fixes that.
        if (
            response.status_code == 401
            and self._refresher is not None
            and _error_payload(response)["error"].get("code") == "invalid_token"
        ):
            renewed = self._refresher(self._token)
            if renewed:
                self._token = renewed
                response = self._send(method, path, body, files)

        if response.status_code >= 400:
            raise ApiError(
                response.status_code, _with_retry_after(response, _error_payload(response))
            )

        if raw:
            return response

        if response.status_code == 204 or not response.content:
            return {}

        try:
            return response.json()
        except ValueError as exc:
            # A 200 the client cannot read is an outage wearing a success code — a proxy
            # interstitial, most often. Never the body in the message; it is unvetted and this
            # string is printed.
            raise TransportError(f"{self._base_url} returned a body kaya could not read") from exc

    def _send(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None,
        files: dict[str, Any] | None = None,
    ) -> httpx.Response:
        try:
            return self._client.request(
                method,
                self._base_url + path,
                headers={"Authorization": f"Bearer {self._token}"},
                json=body,
                files=files,
            )
        except httpx.HTTPError as exc:
            # `from exc` is safe: httpx puts the URL in its messages, never the headers. The same
            # reasoning `app/auth/upstream.py` relies on, and the reason no bearer can reach a log
            # line through this path.
            raise TransportError(f"{self._base_url} is unreachable") from exc

    # -------------------------------------------------------------- lifecycle

    def close(self) -> None:
        """Close the transport, but only the one this client built.

        Closing an injected client would be this object disposing of something it does not own —
        the caller may still be using it, and in tests the same ``MockTransport`` is often shared.
        """
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "KayaClient":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def _safe_filename(name: Any) -> str:
    """A display name reduced to a basename that is safe on a filesystem, or ``""``."""
    base = str(name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    return "" if base in ("", ".", "..") else "".join(c for c in base if c.isprintable())


def _disposition_name(response: httpx.Response) -> str | None:
    """The basename in a ``Content-Disposition: ...; filename*=UTF-8''name`` header, or ``None``.
    Only the last path segment is kept, so a server cannot steer the write out of the directory."""
    header = response.headers.get("content-disposition", "")
    marker = "filename*=UTF-8''"
    if marker not in header:
        return None
    name = unquote(header.split(marker, 1)[1].split(";", 1)[0])
    base = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    return base if base not in ("", ".", "..") else None


def _vault_relative_path(note: dict[str, Any]) -> PurePosixPath:
    """Where `export_all` writes one note, relative to the vault directory.

    ``note["path"]`` is ADR 0008's mutable metadata column: no uniqueness constraint, no format
    enforced by the API (`app/models/note.py`: "the API decides the convention; the column just
    stores what it is told"), so it can be empty, can contain ``..`` if someone typed it by hand
    through `kaya note move`, and carries no guarantee of a ``.md`` suffix. This function is the one
    place that turns it into a filesystem path a whole directory of writes can trust:

    - ``..`` and ``.`` segments, and empty segments from a leading/trailing/doubled ``/``, are
      dropped — the traversal guard. A ``path`` cannot walk `export_all`'s write outside the
      directory the caller named, however it was set.
    - An empty result (an empty ``path``, or one that was *only* traversal segments) falls back to
      ``<ref>.md`` at the vault root — every note has a ref, so this is always available and always
      unique across one export.
    - A last segment with no ``.md``/``.markdown`` suffix gets ``.md`` appended, because a vault
      opened in Obsidian only recognises those two as notes (BREADBOARD.md's R12: "a vault opened in
      Obsidian should just work").
    """
    ref = note["ref"]
    raw = note.get("path") or ""
    segments = [part for part in raw.replace("\\", "/").split("/") if part not in ("", ".", "..")]
    if not segments:
        return PurePosixPath(f"{ref}.md")
    if not segments[-1].lower().endswith((".md", ".markdown")):
        segments[-1] = f"{segments[-1]}.md"
    return PurePosixPath(*segments)


def _read_text(path: Path, *, arg: str) -> str:
    """A file's contents as UTF-8, or the same ``UsageError`` `kaya_cli.parsing.resolve_body` gives
    ``--body-file`` for the same two failures — an unreadable path, or one that is not UTF-8 text.
    """
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise UsageError(f"{arg}: {exc.strerror or 'could not be read'}", arg=arg) from None
    except UnicodeDecodeError:
        raise UsageError(f"{arg}: not valid UTF-8 text", arg=arg) from None


def _title_from_body(body: str) -> str | None:
    """A title from the body's own first line, if — and only if — that line is a markdown
    ``# Heading`` opening the file. Used only when the front matter carried none (an arbitrary
    markdown file with no ``title:`` of its own): the first non-blank line has to be the heading
    for this to apply, so a body that opens with prose and happens to have a heading further down is
    left to the filename fallback instead of guessing which heading the author meant as the title.
    """
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("# "):
            heading = stripped[2:].strip()
            return heading or None
        return None
    return None


def _with_retry_after(response: httpx.Response, payload: dict[str, Any]) -> dict[str, Any]:
    """KAY-177: a `429`'s `Retry-After` header, as ``retry_after`` seconds on the error object.

    The header is the only place the backend says how long to wait, and an adapter never sees
    headers. Only the delta-seconds form is read: a malformed or HTTP-date value is left out rather
    than guessed at, and so is a refusal that carries no header at all.
    """
    raw = response.headers.get("Retry-After", "").strip()
    if response.status_code != 429 or not raw.isdigit():
        return payload
    return {"error": {**payload["error"], RETRY_AFTER_KEY: int(raw)}}


def _error_payload(response: httpx.Response) -> dict[str, Any]:
    """The API's ``{"error": {…}}`` object, or a stand-in when the failure came from elsewhere.

    `app/api/errors.py` guarantees the shape for everything kaya itself refuses, *including*
    Starlette's own `404`/`405`. What it cannot guarantee is a `502` from a proxy in front of kaya,
    which is HTML. Synthesising the same shape here means an adapter has exactly one error object
    to read and never a branch for "the body wasn't JSON".
    """
    try:
        body = response.json()
    except ValueError:
        body = None

    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return body

    return {
        "error": {
            "code": "http_error",
            "message": f"the API answered {response.status_code}",
            "status": str(response.status_code),
        }
    }
