"""The verbs: `note {list,get,create,edit,move,delete}`, `config {set,show,path}`,
`context {install,uninstall,status,print}`, `links`, `backlinks`, and bare `kaya`.

### What a verb is allowed to be

Four lines, and ADR 0004 is the reason it is four rather than forty:

    open a session from the environment  →  call one client method  →  return the ``Payload``

``main`` renders and prints it. A verb never formats, never projects, never truncates, never counts,
never decides a column and never looks at ``--format``. Pandan put those decisions in its CLI, its
MCP adapter called the same client and inherited none of them, and one ``list_cards`` costs 44,902
tokens against 2,689 for the equivalent CLI read. **A formatting rule appearing in this file is a
bug, not a local optimisation** — the review question is "why isn't this in `kaya-client`?" and for
anything shaped like output the answer is always "it should be".

What is genuinely the adapter's, and is therefore here: which client method a word maps to, and how
the positional argument reaches it. That is "how an adapter gets its arguments", which is the one
thing ADR 0004 leaves to the adapter.

**KAN-551 quadrupled the verb count and this file gained no new kind of thing**, which is ADR 0005's
sequencing rule paying out on its own terms: "adding a verb is adding a verb". Every write below is
one client call, every argument is passed through, and nothing here knows what a `409` is.

**KAN-549 added a verb with no word.** ADR 0005 §contract 7's bare `kaya` is ``BARE`` in the table
below, dispatched by the same lookup as everything else, so "content-first" cost this file one row
and one four-line function. The two things a bare invocation has that a verb does not — a banner,
and a slice of the corpus — are both in `kaya_client`, and neither is in this package at all.

### Two tables, because a `config` verb has no session

`config show` has to work **when there is no token**, since finding that out is what it is for. So
the dispatch is split: ``VERBS`` holds the ones that talk to the API and are handed an open
``KayaClient``, ``LOCAL_VERBS`` holds the ones that only read and write the local configuration. One
table with a nullable client would have made every note verb check whether it had one, and the
mistake it invites — opening a session to run `config path` — is the one that makes the verb useless
on the machine where it is needed.

`tests/test_verbs.py` asserts the union of the two matches the parser exactly, and that they are
disjoint, so a word cannot be added to one table, forgotten in the other, and silently dispatch to
whichever was checked first.

**KAN-1198 joins `config`'s three verbs in `LOCAL_VERBS` for the identical reason.**
`context install`/`uninstall`/`status` read and write `.claude/settings.json` and resolve kaya's
own credential, but never open a `KayaClient` session of their own — `context print` is the one
context verb that does (it calls `client.recent_notes`, same as bare `kaya`), so it is the one
context row in `VERBS`. See `kaya_cli.context`'s module docstring for the hook mechanism itself;
`--hook` mode bypasses both tables entirely (`__main__.main` dispatches it directly, before
`verbs.run`).

**KAN-1743's `auth {login,logout,status}` join `LOCAL_VERBS` for a sharper version of the same
reason.** `open_client()` raises `MissingCredential` when no token is configured — exactly the
state `auth login` starts from, so it cannot be handed an already-open `KayaClient` the way `VERBS`'
rows are. `auth login` still talks to the network (unauthenticated `/auth/device/*` calls, via
`kaya_client.device_login`), which `config`'s own local verbs never do — "local" is about *not
depending on an existing session*, not about staying offline.

### The ref is passed through untouched, on six verbs now

`kaya note get note-12` sends ``note-12``. ADR 0008 puts every spelling through one resolver in
`backend/app/api/refs.py`, so a missing note is the same `404` byte for byte whichever spelling
asked for it, and ``#NOTE-12`` is a `400` rather than a silent success. Normalising here would be a
second resolver, and the first thing a second resolver does is disagree with the first. That now
applies to six verbs rather than one, and none of them may grow an opinion: `edit`, `move`,
`delete` and KAN-566's `links` and `backlinks` hand ``args.ref`` to the client exactly as
`get` does.

`backlinks` is the verb where that discipline earns the most. `kaya backlinks KAN-501` is a `400`
``invalid_note_ref`` from the API — SLICES §V5's demo asks for it and this card ships the note case
only — and it has to *stay* a refusal rather than becoming something clever here. A CLI that noticed
the ``KAN-`` prefix and reached for a different endpoint would be a second ref parser in the one
place ADR 0008 forbids one, and the `400`'s own message ("Use NOTE-12, note-12 or 12") is a better
answer than an empty list.

### The transport seam

``open_client`` is imported into this module's namespace and called by name, so a test replaces it
with ``monkeypatch.setattr(verbs, "open_client", …)`` and drives the whole CLI — argv, parser,
verb, client, ``render``, stdout, exit code — against an ``httpx.MockTransport``. That is what makes
SLICES §V2a's six failure classes provable end to end rather than at the seam: a `404` in
`tests/test_failure_classes.py` is a real `404` travelling the real path, with no network and no PAT
anywhere near this repository.

### No verb prompts, ever

ADR 0005 §contract 9 says a verb must not prompt when stdin is not a tty. Nothing here reads stdin
at all — not conditionally, not behind an ``isatty`` check — so there is no tty branch to get wrong
and a missing token is a structured refusal rather than a hang. `tests/test_no_prompting.py` guards
it from both sides: the process answers with stdin closed, and no interactive builtin appears in the
package's source.

That guard is the reason `note create` takes ``--body`` and ``--body-file`` and **not** a bare ``-``
for the standard input. A dash would be an explicit request rather than a prompt, so it would not
violate contract 9 as written — but implementing it means the string the structural half of that
test forbids appears in this package, and the guard would have to be relaxed from "there is no
interactive read anywhere" to "there is one and it is the right one". The stronger guard is worth
more than the convenience, and the convenience is not even lost: the shell already spells it,
``--body-file /dev/stdin``, with no code here at all.
"""

import time
import webbrowser
from argparse import Namespace
from collections.abc import Callable, Mapping

from kaya_client import (
    API_URL_ENV,
    TOKEN_ENV,
    KayaClient,
    Payload,
    UsageError,
    api_url,
    open_client,
    path_payload,
    poll_once,
    request_device_code,
    save_login,
    self_update,
    settings_payload,
    token_status_payload,
    unset_token,
    write_settings,
)

from kaya_cli import __version__, context
from kaya_cli.parsing import resolve_body

NOTE = "note"
LIST = "list"
GET = "get"
CREATE = "create"
EDIT = "edit"
MOVE = "move"
FORMAT = "format"
HISTORY = "history"
DIFF = "diff"
DELETE = "delete"
TRASH = "trash"
RESTORE = "restore"
RESTORE_VERSION = "restore-version"
PURGE = "purge"
TREE = "tree"
OUTLINE = "outline"
APPEND = "append"
EXPORT = "export"
IMPORT = "import"

LINKS = "links"
BACKLINKS = "backlinks"
MENTIONS = "mentions"
ATTACH = "attach"
ATTACHMENTS = "attachments"
ATTACHMENT_GET = "attachment-get"
ATTACHMENT_DELETE = "attachment-delete"

EXPORT_ALL = "export-all"
IMPORT_ALL = "import-all"
"""R12's corpus verbs (KAN-1062/1063) — top-level, like `links`/`backlinks`, but **not** spelled
``export``/``import``: `mcp/tests/test_cli_parity.py`'s `declared_flags` keys `__main__.py`'s
subparsers on the bare word alone and refuses (by its own docstring's design) two `add_parser`
calls sharing one word, since it cannot then say which verb a flag belongs to. `note export` and
`note import` already own those two words; a top-level verb with the same spelling BREADBOARD.md's
R12 table originally used (`kaya export --all`, `kaya import --dir`) would be exactly the collision
that guard exists to catch. `export-all`/`import-all` are single, self-describing words instead —
"which subset" is answered by the word itself, so neither takes a marker flag the way the R12 draft
had `--all` do that job."""
"""KAN-566's two verbs, and they are **top-level words rather than ``note`` subcommands**.

SLICES §V5 build-plan step 6 spells them ``kaya links`` and ``kaya backlinks``, and the wording is
worth following rather than tidying into ``note links``, because there is an argument behind it. A
``note`` subcommand asserts that its positional is a note — that is what the group *means*, and
`--help` says so — and `backlinks` is the one verb in this CLI whose namespace is genuinely still
open: SLICES §V5's demo asks for ``kaya backlinks KAN-501``, which is not a note ref and cannot be
one (ADR 0008). Today the answer to that is a `400` from the ref resolver, because this card ships
the note case only and says so; the day a ticket case lands it is a wider vocabulary for *this*
word, not a word that has to move out of a group it was never true of.

They are also the first rows in ``VERBS`` whose key is ``(word, None)``. The pair is
``(command, subcommand)`` and a top-level verb has no subcommand, so the ``None`` is argparse's own
answer rather than a sentinel — the same ``None`` ``build_parser``'s ``set_defaults`` leaves for a
bare `kaya`, and the reason both dispatch through one lookup with no branch.
"""

WORKSPACES = "workspaces"
WORKSPACE_GET = "workspace-get"
WORKSPACE_CREATE = "workspace-create"
WORKSPACE_DELETE = "workspace-delete"
MEMBERS = "members"
MEMBER_ADD = "member-add"
MEMBER_ROLE = "member-role"
MEMBER_REMOVE = "member-remove"
MEMBER_LEAVE = "member-leave"
WHOAMI = "whoami"
"""KAY-175's workspace verbs (ADR 0017): **flat top-level words, not a `workspace` group**, for
`export-all`'s reason. `mcp/tests/test_cli_parity.py` keys subparsers on the bare word alone, and
`workspace list/get/create/delete` and `member add/remove` would repeat `list`, `get`, `create` and
`delete`, which `note` owns. A workspace is addressed by its numeric id (it has no ref), a member by
the account's uuid. `member-leave` is `whoami` plus `member-remove` on your own id."""

CONFIG = "config"
SET = "set"
SHOW = "show"
PATH = "path"

AUTH = "auth"
LOGIN = "login"
LOGOUT = "logout"
CHECK = "check"
"""`auth {login,logout,check}` (ADR 0013, KAN-1743): RFC 8628 device-flow login against kaya's own
authorization server (ADR 0012). **Not `status`**, even though ADR 0013/pandan ADR 0024 both call
it that — `context` already owns that bare word, and `mcp/tests/test_cli_parity.py`'s reader keys
`__main__.py`'s subparsers on the word alone, refusing two verbs that share one (see `context.py`'s
own module docstring, which hit the identical collision against `config show` and picked `print`
for the same reason)."""

UPDATE = "update"
"""`kaya update [--check]`: replace this release binary with the latest one, after verifying its
SHA-256 (`kaya_client.update`). A flat word and **CLI-only on purpose**: an MCP tool that rewrote
the host's executable would be a remote-code-replacement surface, and MCP only narrows the CLI."""

CONTEXT = "context"
INSTALL = "install"
UNINSTALL = "uninstall"
STATUS = "status"
PRINT = "print"
"""R18/KAN-1198's ambient `SessionStart` hook (`kaya-cli/context.py`): `context
{install,uninstall,status,print}`. `print` rather than pandan's own `show` — see `context.py`'s
module docstring for why `show` was unavailable (`config show` already owns that word, and
`mcp/tests/test_cli_parity.py`'s reader refuses two verbs sharing a bare word)."""

BARE: tuple[None, None] = (None, None)
"""ADR 0005 §contract 7's bare `kaya`, as a row in ``VERBS`` like everything else (KAN-549).

**It is a verb with no word**, which is the whole of how this card avoided a special case. The two
``None``s are what `build_parser`'s ``set_defaults`` leaves on the namespace when argv named no
command, so `run` below dispatches it through the same table lookup as `note list` — no branch, no
second session-opening path, and the client is closed by the same ``with``.

It is deliberately **not** reachable from the parser, so `tests/test_verbs.py`'s "every parser word
has a verb" assertion names it explicitly rather than deriving it. A word that dispatched here would
be a second spelling of a bare invocation.
"""

Verb = Callable[[KayaClient, Namespace], Payload]
LocalVerb = Callable[[Namespace], Payload]


# ------------------------------------------------------------------------------ notes


def _overview(client: KayaClient, _args: Namespace) -> Payload:
    """Bare `kaya`: the caller's most recent notes. **One client call, like every other verb.**

    The number of rows, the order and the fact that a slice happened at all are
    `KayaClient.recent_notes`' — see its docstring, and `payloads.Payload.limited_to` for why a
    slice is the client's business and not an adapter's. A ``[:5]`` written here instead would be
    exactly the projection rule this module's docstring says is a bug rather than a local
    optimisation, and V6's MCP server would inherit none of it.

    The banner above these rows is not this function's either, and it is not any payload's: see
    `kaya_cli.__main__.main`, which prints `kaya_client.overview` beside what ``render`` returned.
    """
    return client.recent_notes()


def _note_list(client: KayaClient, args: Namespace) -> Payload:
    """`note list`, with KAN-559's `--q` forwarded exactly as argv carried it.

    ``args.q`` is ``None`` when the flag was not given, which is the one value that makes
    ``KayaClient.list_notes`` add no query parameter at all — the same plain list this verb has
    always made. A present value, blank or not, goes to the client untouched: what a blank search
    term means is `app/api/search.py`'s decision, not this adapter's, and it comes back as an
    `ApiError` `render` already knows how to print.

    KAY-140: ``--limit``/``--cursor`` are forwarded the same way and the page's ``next_cursor``
    comes back on the payload. One page per call, as `kaya_client` documents; the CLI loops nowhere.
    """
    return client.list_notes(
        args.q,
        workspace_id=args.workspace,
        personal=args.personal,
        cursor=args.cursor,
        limit=args.limit,
    )


def _note_get(client: KayaClient, args: Namespace) -> Payload:
    return client.get_note(args.ref, section=args.section)


def _note_outline(client: KayaClient, args: Namespace) -> Payload:
    """`note outline <ref>` (KAY-220): the heading map; the parsing is the client's."""
    return client.note_outline(args.ref)


def _note_append(client: KayaClient, args: Namespace) -> Payload:
    """`note append <ref> [--section H]` (KAY-220): one client call; the text is `--body`'s."""
    text = resolve_body(args)
    if text is None:
        raise UsageError("name the text to append with --body or --body-file", arg="body")
    return client.append_to_note(
        args.ref, text, section=args.section, if_updated_at=args.if_updated_at
    )


def _note_create(client: KayaClient, args: Namespace) -> Payload:
    return client.create_note(
        args.title,
        body=resolve_body(args),
        path=args.path,
        workspace_id=args.workspace,
        format_hint=True,
    )


def _note_edit(client: KayaClient, args: Namespace) -> Payload:
    if args.section is not None:
        text = resolve_body(args)
        if text is None or args.title is not None or args.path is not None:
            raise UsageError(
                "--section replaces one section: give --body or --body-file, and no "
                "--title or --path",
                arg="section",
            )
        return client.edit_section(
            args.ref, args.section, text, if_updated_at=args.if_updated_at
        )
    return client.update_note(
        args.ref,
        title=args.title,
        body=resolve_body(args),
        path=args.path,
        if_updated_at=args.if_updated_at,
        format_hint=True,
    )


def _note_move(client: KayaClient, args: Namespace) -> Payload:
    return client.move_note(
        args.ref, args.path, workspace_id=args.workspace, personal=args.personal
    )


def _note_format(client: KayaClient, args: Namespace) -> Payload:
    """`note format <ref> [--check]` (KAN-1816): one client call, like `move` — no endpoint of its
    own. The client refuses `--check` with a precondition."""
    return client.format_note(args.ref, check=args.check, if_updated_at=args.if_updated_at)


def _note_history(client: KayaClient, args: Namespace) -> Payload:
    """`note history <ref>` (KAY-138): every version, newest first, with who made it."""
    return client.history(args.ref)


def _note_diff(client: KayaClient, args: Namespace) -> Payload:
    """`note diff <ref> [from] [to]` (KAY-138): one client call; the ordinals and the diff itself
    are `KayaClient.diff_versions`' (ADR 0004)."""
    return client.diff_versions(args.ref, args.from_version, args.to_version)


def _note_restore_version(client: KayaClient, args: Namespace) -> Payload:
    """`note restore-version <ref> <version>` (KAY-221): one client call; saved as a new version."""
    return client.restore_version(args.ref, args.number, if_updated_at=args.if_updated_at)


def _note_delete(client: KayaClient, args: Namespace) -> Payload:
    return client.delete_note(args.ref)


def _note_trash(client: KayaClient, args: Namespace) -> Payload:
    """`note trash`: the trashed notes, one page (KAY-139), paged like `note list`."""
    return client.list_trash(
        workspace_id=args.workspace, personal=args.personal, cursor=args.cursor, limit=args.limit
    )


def _note_restore(client: KayaClient, args: Namespace) -> Payload:
    return client.restore_note(args.ref)


def _note_purge(client: KayaClient, args: Namespace) -> Payload:
    return client.purge_note(args.ref)


def _note_tree(client: KayaClient, args: Namespace) -> Payload:
    """`note tree [path]` (KAY-219): one level of the folder tree; the grouping is the client's."""
    return client.note_tree(args.path, workspace_id=args.workspace, personal=args.personal)


def _note_export(client: KayaClient, args: Namespace) -> Payload:
    """`note export <ref>` (R12/KAN-1060). ``--out`` is `args.out`, ``None`` when omitted — the
    same "pass what argv carried, let the client decide the default" shape every write verb here
    already has (see `KayaClient.export_note`'s own default)."""
    return client.export_note(args.ref, args.out)


def _note_import(client: KayaClient, args: Namespace) -> Payload:
    """`note import <file>` (R12/KAN-1061). One argument, passed through untouched."""
    return client.import_note(args.file)


def _export_all(client: KayaClient, args: Namespace) -> Payload:
    """`export-all <dir>` (R12/KAN-1062)."""
    return client.export_all(args.directory)


def _import_all(client: KayaClient, args: Namespace) -> Payload:
    """`import-all <dir>` (R12/KAN-1063)."""
    return client.import_dir(args.directory)


def _links(client: KayaClient, args: Namespace) -> Payload:
    return client.links(args.ref)


def _backlinks(client: KayaClient, args: Namespace) -> Payload:
    """`kaya backlinks <ref>`: the notes linking to this one. One client call, like every other.

    Nothing here knows that the payload it returns is a *note* collection while `links`' is a
    ``link`` collection — that difference is `KayaClient`'s, attached at the call, which is why
    ``--fields``, ``--full``, the aggregate and the ``help:`` templates all come out right for both
    words without a line in this file distinguishing them (ADR 0004).
    """
    return client.backlinks(args.ref)


def _mentions(client: KayaClient, args: Namespace) -> Payload:
    """`kaya mentions <KAN-12>`: the notes citing a Pandan card or epic (KAY-217)."""
    return client.mentions(args.target)


def _attach(client: KayaClient, args: Namespace) -> Payload:
    """`kaya attach <ref> <file>` (KAY-229)."""
    return client.attach_file(args.ref, args.file)


def _attachments(client: KayaClient, args: Namespace) -> Payload:
    return client.list_attachments(args.ref)


def _attachment_get(client: KayaClient, args: Namespace) -> Payload:
    return client.download_attachment(args.ref, args.attachment_id, args.out)


def _attachment_delete(client: KayaClient, args: Namespace) -> Payload:
    return client.delete_attachment(args.ref, args.attachment_id)


def _workspaces(client: KayaClient, _args: Namespace) -> Payload:
    return client.list_workspaces()


def _workspace_get(client: KayaClient, args: Namespace) -> Payload:
    return client.get_workspace(args.workspace_id)


def _workspace_create(client: KayaClient, args: Namespace) -> Payload:
    return client.create_workspace(args.name)


def _workspace_delete(client: KayaClient, args: Namespace) -> Payload:
    return client.delete_workspace(args.workspace_id)


def _members(client: KayaClient, args: Namespace) -> Payload:
    return client.list_members(args.workspace_id)


def _member_add(client: KayaClient, args: Namespace) -> Payload:
    return client.add_member(args.workspace_id, args.role, email=args.email, user_id=args.user_id)


def _member_role(client: KayaClient, args: Namespace) -> Payload:
    return client.set_member_role(args.workspace_id, args.user_id, args.role)


def _member_remove(client: KayaClient, args: Namespace) -> Payload:
    return client.remove_member(args.workspace_id, args.user_id)


def _member_leave(client: KayaClient, args: Namespace) -> Payload:
    return client.leave_workspace(args.workspace_id)


def _whoami(client: KayaClient, _args: Namespace) -> Payload:
    return client.whoami()


# ----------------------------------------------------------------------------- config


def _config_show(_args: Namespace) -> Payload:
    return settings_payload()


def _config_path(_args: Namespace) -> Payload:
    return path_payload()


def _config_set(args: Namespace) -> Payload:
    """Write the named settings and return the effective configuration afterwards.

    Keyed by environment name because that is the one vocabulary `kaya_client.config` names a
    setting in; it translates to the file's spelling itself (`file_key`), so this package holds no
    opinion about what the file looks like.

    **What comes back is the effective configuration, not the file.** If a shell exports
    ``KAYA_API_URL`` and the caller then sets ``api_url`` in the file, the row still shows the
    exported value with ``source`` reading ``environment`` — which is the truth, and the one thing a
    caller in that situation most needs told. A verb that echoed the file back would confirm a write
    that changes nothing about the next command.
    """
    return write_settings({API_URL_ENV: args.api_url, TOKEN_ENV: args.token})


# ------------------------------------------------------------------------------- auth


def _login_narrowing(args: Namespace) -> dict[str, object]:
    """ADR 0020: `--workspace ID` (repeatable), `--personal-only` and `--no-personal` become the
    token's allow-list, and nothing at all when none was given. A narrowing that reaches nothing
    is a usage error here rather than a `422` after the browser has opened."""
    ids = list(args.workspace_ids or [])
    if args.personal_only and (ids or args.no_personal):
        raise UsageError("--personal-only cannot be combined with --workspace or --no-personal")
    if args.no_personal and not ids:
        raise UsageError("--no-personal needs at least one --workspace ID")
    narrowing: dict[str, object] = {}
    if args.personal_only:
        narrowing["workspace_ids"] = []
    elif ids:
        narrowing["workspace_ids"] = ids
    if args.no_personal:
        narrowing["allow_personal"] = False
    return narrowing


def _auth_login(args: Namespace) -> Payload:
    """`kaya auth login` (ADR 0013, KAN-1743): RFC 8628 device-flow login, no token required to
    start — the same reason `config show` is a local verb, this one must be too: `open_client()`
    would raise `MissingCredential` before this ever ran, on the one command whose entire job is
    supplying that credential for the first time.

    **The interactive loop lives here, not in `kaya_client.device_login`** — printing the code,
    best-effort-opening a browser, and sleeping between polls are this adapter's own terminal
    concerns, the same split `kaya_client`'s own module docstring argues for. `time.sleep` between
    polls rather than on the way in: the first poll happens only after the human has had the full
    interval to act, matching `gh auth login`'s own cadence and RFC 8628's suggested floor.

    Every failure — denied, expired, unreachable — is a `KayaError` this function lets propagate
    unhandled, exactly like every other verb in this file; `main`'s single funnel reports it.

    On success, the minted `kaya_pat_…` is written straight to the config file and **never
    printed** — device flow's whole point is that a human never has to see or copy the raw secret,
    unlike the Tokens UI's manual "copy this now" reveal (R7.1). The returned `Payload` is
    `write_settings`' own effective-configuration row, the identical shape `config set --token`
    already produces, so the confirmation says "token: set" rather than repeating the secret.
    """
    code = request_device_code(api_url(), args.scope, **_login_narrowing(args))
    print(f"First, visit this link in your browser:\n\n  {code.verification_uri_complete}\n")
    print(f"If it doesn't open automatically, enter this code: {code.user_code}\n")
    webbrowser.open(code.verification_uri_complete)

    interval = code.interval
    while True:
        time.sleep(interval)
        result = poll_once(api_url(), code.device_code)
        if result == "slow_down":
            interval += 5
            continue
        if result == "pending":
            continue
        break

    return save_login(result.token, result.refresh_token)


def _auth_logout(_args: Namespace) -> Payload:
    """`kaya auth logout`: remove the stored `kaya_pat_…` from the config file. Idempotent — logging
    out twice is not an error, matching `kaya_client.config.unset_token`'s own stance. Cannot revoke
    a `KAYA_TOKEN` set in the environment, and does not claim to (see that function's docstring)."""
    return unset_token()


def _auth_status(_args: Namespace) -> Payload:
    """`kaya auth check`: is a credential configured, and where would it come from. The
    auth-specific row of `config show` — see `token_status_payload`'s own docstring for why this is
    not simply an alias for `config show`."""
    return token_status_payload()


def _update(args: Namespace) -> Payload:
    """`kaya update`: one client call; refusals, download and checksum are the client's."""
    return self_update(__version__, check=args.check)


VERBS: Mapping[tuple[str | None, str | None], Verb] = {
    BARE: _overview,
    (NOTE, LIST): _note_list,
    (NOTE, GET): _note_get,
    (NOTE, CREATE): _note_create,
    (NOTE, EDIT): _note_edit,
    (NOTE, MOVE): _note_move,
    (NOTE, FORMAT): _note_format,
    (NOTE, HISTORY): _note_history,
    (NOTE, DIFF): _note_diff,
    (NOTE, DELETE): _note_delete,
    (NOTE, TRASH): _note_trash,
    (NOTE, RESTORE): _note_restore,
    (NOTE, RESTORE_VERSION): _note_restore_version,
    (NOTE, PURGE): _note_purge,
    (NOTE, TREE): _note_tree,
    (NOTE, OUTLINE): _note_outline,
    (NOTE, APPEND): _note_append,
    (NOTE, EXPORT): _note_export,
    (NOTE, IMPORT): _note_import,
    (LINKS, None): _links,
    (BACKLINKS, None): _backlinks,
    (MENTIONS, None): _mentions,
    (ATTACH, None): _attach,
    (ATTACHMENTS, None): _attachments,
    (ATTACHMENT_GET, None): _attachment_get,
    (ATTACHMENT_DELETE, None): _attachment_delete,
    (EXPORT_ALL, None): _export_all,
    (IMPORT_ALL, None): _import_all,
    (WORKSPACES, None): _workspaces,
    (WORKSPACE_GET, None): _workspace_get,
    (WORKSPACE_CREATE, None): _workspace_create,
    (WORKSPACE_DELETE, None): _workspace_delete,
    (MEMBERS, None): _members,
    (MEMBER_ADD, None): _member_add,
    (MEMBER_ROLE, None): _member_role,
    (MEMBER_REMOVE, None): _member_remove,
    (MEMBER_LEAVE, None): _member_leave,
    (WHOAMI, None): _whoami,
    (CONTEXT, PRINT): context.cmd_print,
}
"""``(command, subcommand)`` → the client method that answers it, for the verbs that need a session.

A table rather than an ``if`` chain, so `build_parser` and this module cannot drift about which
words exist: `tests/test_verbs.py` asserts that every parser word has a row and every row is a
parser word — plus ``BARE``, the one row with no word, named there rather than derived.
"""

LOCAL_VERBS: Mapping[tuple[str, str | None], LocalVerb] = {
    (UPDATE, None): _update,
    (CONFIG, SET): _config_set,
    (CONFIG, SHOW): _config_show,
    (CONFIG, PATH): _config_path,
    (AUTH, LOGIN): _auth_login,
    (AUTH, LOGOUT): _auth_logout,
    (AUTH, CHECK): _auth_status,
    (CONTEXT, INSTALL): context.cmd_install,
    (CONTEXT, UNINSTALL): context.cmd_uninstall,
    (CONTEXT, STATUS): context.cmd_status,
}
"""The verbs that never open a session. See this module's docstring for why they are a second table.

They still return a ``Payload`` and are still printed by ``render``: "local" is about the transport,
not about the output contract, and a `config show` that formatted itself would be exactly the ADR
0004 leak this package exists not to have.
"""


def run(args: Namespace) -> Payload:
    """Dispatch one parsed invocation and return the payload it produced.

    Every failure leaves as a ``KayaError`` — ``MissingCredential`` from the configuration,
    ``TransportError`` or ``ApiError`` from the client, ``UsageError`` from a write that named
    nothing to change — and ``main``'s single funnel turns it into a structured row and an exit
    number. This function catches nothing on purpose.

    A note verb resolves its credential *before* it reads a ``--body-file``, because the session is
    opened first. Both are refusals with their own exit code and neither hides the other across two
    runs, so the order is not worth an extra branch here.
    """
    word = (args.command, args.subcommand)

    local = LOCAL_VERBS.get(word)
    if local is not None:
        return local(args)

    verb = VERBS[word]
    with open_client() as client:
        return verb(client, args)
