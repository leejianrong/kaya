"""The single entry point behind the `kaya` console script.

There is exactly one console script (Q39, ADR 0007 §4). Since KAN-566 it has eleven verbs — `note
{list,get,create,edit,move,delete}`, `config {set,show,path}` and the two top-level link reads,
`links <ref>` and `backlinks <ref>` — plus the three formats ADR 0005 §contract 1 publishes. ADR
0005 sequences the output layer *before* the behaviour that goes through it, and the whole of this
file is what that sequencing bought: the verbs are a subparser and a dispatch table, because the
layer they print through was already finished when they arrived.
KAN-551 quadrupled the verb count; ``main`` below gained one conditional, and only after a
review found the eager one was a lockout (the comment there has it).

`--version` (KAN-543) is here too, in the *first* release rather than the fifth: a CLI that cannot
say which build it is makes every other guarantee unverifiable in the field. Both of its forms are
printed by ``kaya_client.version_line``, so V6's MCP server reports provenance the same way.

### The shape of ``main``

    parser = build_parser()
    try:  parse → resolve the format → run the verb → print what `render` returned
    except ParserExit:  return its status      # --help
    except KayaError:   return report(..., fmt)  # every failure, one funnel

Three lines of that are load-bearing and each is load-bearing for a different reason:

- **The parse is inside the ``try``.** `parsing.StructuredParser` turns every argparse exit into an
  exception, so a bad flag and a `404` leave through the same funnel and get the same treatment:
  a structured row on stdout, the number from `failures.EXIT_FOR_CODE`.
- **The format is resolved after the parse and before the verb**, so a failure *from the verb* is
  reported in the format the user asked for. A failure from the parse is reported in ``human``,
  because argv never got far enough to name one.
- **``render`` is called here and nowhere else in this package.** `verbs.run` returns a ``Payload``
  and this line turns it into bytes. That is the entire ADR 0004 boundary, visible in one statement:
  if a second place in `kaya-cli` ever formats a payload, it will be a line added next to this one.
  ``--fields`` (KAN-546) and ``--full`` (KAN-547) arrive on that same line and **not** through
  `verbs.run`, which is the boundary doing its job: a verb that took a projection or a truncation
  argument would be a verb with an opinion about the payload's shape, and the client's steps already
  have the only ones there are. `verbs.py` has not changed for either card. KAN-551 split the
  ``verbs.run(args)`` call out of that statement onto its own line so the payload can be inspected
  before it is rendered — see the comment there — but ``render`` is still called exactly once.

`--version` is a plain flag handled here rather than argparse's ``action="version"``: the built-in
prints and raises ``SystemExit`` from inside the parser, which would put an exit path outside the
return value the named-code table hangs off. ``main`` is the only thing in this package that decides
an exit code.

### Bare `kaya`

**Live state since KAN-549**, which is ADR 0005 §contract 7 arriving: three banner lines, the
caller's five most recently updated notes, the aggregate over *those five*, and the `help:`
templates. Exit `0`. With no token it is the structured `no_credential` row on stdout and exit `1` —
the same funnel every other failure takes, which is why there is no traceback to prevent.

Three things about it are decisions rather than layout:

- **It is a verb** (`verbs.BARE`), dispatched by the same table lookup as `note list`. So it opens
  its session, closes it, reports its failures and renders its payload through the code every other
  verb already uses, and this file gained no second path for it.
- **The banner is not a payload and does not go through ``render``.** `kaya_client.overview` takes
  three strings — program, version, executable path — and no ``Payload``, so it *cannot* format a
  result. That is what keeps "``render`` is called here and nowhere else" true with a banner on
  screen: the two are joined by ``BLOCK_GAP`` on the print below, not by a second rendering. The
  same door ``version_string`` already takes, for the reason `kaya_client.provenance` gives.
- **A bare invocation has no output flags**, because the top-level parser has none — ``--format``,
  ``--fields`` and ``--full`` live on the verbs. `kaya --format json` is a usage error, unchanged
  from V2a, and the alternative is worse than it looks: a banner is prose and would have to be
  either invalid JSON in front of a document or a key inside one, and `kaya note list --format json`
  already answers the question that reaches for. So the banner is `human`'s alone by construction
  rather than by a suppression rule, which is the same shape `hints` has for `help:` lines.
"""

import argparse
import os
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from kaya_client import (
    BLOCK_GAP,
    Format,
    KayaError,
    build_sha,
    overview,
    render,
    update_notice,
    version_line,
)
from kaya_client import DESCRIPTION as PRODUCT

from kaya_cli import __version__, context, verbs
from kaya_cli.failures import EXIT_OK, report
from kaya_cli.parsing import (
    API_URL_FLAG,
    BODY_FILE_FLAG,
    BODY_FLAG,
    CHECK_FLAG,
    CURSOR_FLAG,
    EMAIL_FLAG,
    LIMIT_FLAG,
    NO_TEXT_LIMIT,
    OUT_FLAG,
    PATH_FLAG,
    PRECONDITION_FLAG,
    QUERY_FLAG,
    SECTION_FLAG,
    TITLE_FLAG,
    TOKEN_FLAG,
    USER_ID_FLAG,
    WORKSPACE_FLAG,
    ParserExit,
    StructuredParser,
    output_flags,
    resolve_fields,
    resolve_format,
    resolve_text_limit,
)

PROG = "kaya"

DESCRIPTION = f"{PROG} — {PRODUCT}."
"""argparse's header, built from `kaya_client.overview.DESCRIPTION` rather than written again.

The banner's second line and this one are then the same sentence by construction. Two copies would
drift the first time one of them was improved, and which one a user meets depends on whether they
typed a command — the worst way for a product description to be inconsistent."""

EPILOGUE = (
    "Bare `kaya` prints this build, where it is installed, and your five most recently updated\n"
    "notes. Notes: `note list`, `note get <ref>`, `note create <title>`, `note edit <ref>`,\n"
    "`note move <ref> <path>`, `note format <ref> [--check]`, `note delete <ref>` (to the trash),\n"
    "`note trash`, `note restore <ref>`, `note purge <ref>`. Links:\n"
    "`links <ref>` for what a note points at, `backlinks <ref>` for what points at it.\n"
    "Export/import (R12): `note export <ref>`,\n"
    "`note import <file>`, `export-all <dir>`, `import-all <dir>`. Configuration:\n"
    "`config show`, `config set`, `config path`. Update: `update [--check]` replaces a release\n"
    "binary after verifying its checksum. Sign in (R20): `auth login` (device flow),\n"
    "`auth logout`, `auth check`. Ambient session context (R18): `context install`\n"
    "wires a Claude Code SessionStart hook so an agent session starts with your recent notes;\n"
    "`context uninstall`, `context status`, `context print [--hook]`. `note list --q TERM`\n"
    "searches title and body; `--fields a,b,c` selects columns on a list, and prose is cut to\n"
    "KAYA_MAX_TEXT_CHARS (default 500) unless `--full`. A note is addressed as NOTE-12, note-12\n"
    "or 12, never by its path. Workspaces (ADR 0017): `workspaces`,\n"
    "`workspace-get|create|delete`, `members <id>`, `member-add|member-role|member-remove`,\n"
    "`member-leave <id>`, `whoami`; `note move REF --workspace ID|--personal` moves a note.\n"
    "See docs/SLICES.md and docs/roadmap/BREADBOARD.md."
)

NOTE_HELP = "create, read, change and delete the notes you own"

CONFIG_HELP = "read and write the local kaya configuration"

AUTH_HELP = "sign in with a device-flow login, sign out, or check whether a token is configured"

CONTEXT_HELP = (
    "install/uninstall the Claude Code SessionStart hook that gives an agent session your "
    "recent notes (R18/KAN-1198)"
)

REF_HELP = "the note, as NOTE-12, note-12 or 12"


def version_string() -> str:
    """ADR 0007 §1's line for this build: `kaya X.Y.Z (sha)`, or the source-checkout form."""
    return version_line(PROG, __version__)


def executable_path() -> str:
    """**Which** `kaya` is running — the second line of KAN-549's banner.

    ADR 0007's whole point is that a build must be able to say what it is, and a sha answers half of
    that question. The other half is *where the thing that printed it lives*, because the failure
    ADR 0007 exists for — "a stale binary became indistinguishable from current source" — is a
    failure about which copy is on the ``PATH``. Printed next to the version line the two are one
    diagnostic; printed alone, either is half of one.

    So this is **the path of the program**, not of the interpreter, and the three environments it
    has to answer in disagree about what that means:

    - **A frozen release asset** (PyInstaller, KAN-544). ``sys.executable`` *is* `kaya`, because the
      bootloader is the interpreter, and ``sys.argv[0]`` may be a relative name the user typed. So
      ``sys.frozen`` is checked first and ``sys.executable`` wins.
    - **An installed console script** (`uv tool install`, a venv). ``sys.executable`` is
      ``…/bin/python``, which is the wrong answer — it names the interpreter every Python program on
      the machine shares. ``sys.argv[0]`` is the script, and it is a bare ``kaya`` when the shell
      found it on the ``PATH``, so `shutil.which` recovers the directory that ``PATH`` actually
      resolved to. That is the useful fact: "you have two kayas installed" is precisely the
      confusion this line settles.
    - **A source checkout** (``python -m kaya_cli``, ``uv run``). ``sys.argv[0]`` is the
      ``__main__.py`` inside the checkout, which is again the right answer — it names the tree, and
      the version line above it already says "source checkout, not a released build".

    Symlinks are resolved, because the question is which file runs and not which name was typed. The
    README documents a symlink as the supported way to have a short alias (ADR 0007 §4 allows
    exactly one console script), so an unresolved answer would name the alias and hide the target.

    It is here rather than in `kaya_client` because only an adapter has an ``argv`` — the same split
    `kaya_client.provenance` makes, where the client owns the *line* and the caller supplies the
    facts. A resolution that fails at any step degrades to the program name rather than raising: a
    banner is a diagnostic, and one that crashes while identifying itself is worse than a vague one.
    """
    if getattr(sys, "frozen", False):  # pragma: no cover - only true inside a PyInstaller build
        return _resolved(sys.executable)

    invoked = sys.argv[0] if sys.argv else ""
    if invoked and os.sep not in invoked:
        invoked = shutil.which(invoked) or invoked
    return _resolved(invoked) if invoked else PROG


def _resolved(path: str) -> str:
    """``path`` absolute and symlink-free, or exactly what was passed if it cannot be resolved."""
    try:
        return str(Path(path).resolve())
    except OSError:  # pragma: no cover - a path the filesystem refuses to answer about
        return path


def update_notice_line() -> str | None:
    """The one "update available" line a bare `kaya` may add under its banner (KAY-E28), or None.

    Only for a person at a terminal (stdout is a TTY) on a stamped release build; the cached,
    once-a-day, 2 s lookup, its opt-outs and its silence on failure are
    `kaya_client.update_notice`'s.
    Never reached for `--version`, `--format json|toon`, any verb but bare `kaya`, or MCP."""
    return update_notice(
        __version__,
        interactive=sys.stdout.isatty(),
        release_build=build_sha() is not None,
    )


def build_parser() -> StructuredParser:
    """The argument parser, verbs and all.

    A ``StructuredParser`` rather than an ``ArgumentParser``: same configuration, but every exit
    argparse would take becomes an exception ``main`` can answer for, and a usage error emits both
    halves of ADR 0005 §contract 3 instead of only the stderr one. Subparsers inherit it through
    ``parser_class``, so `kaya note lst` fails exactly the way `kaya --nope` does — which is the
    reason `parsing` bothered to override ``exit`` as well as ``error``.

    ``note``'s subparsers are ``required=True`` so that bare `kaya note` is a usage error naming the
    words it accepts. The *top-level* set is not required, because bare `kaya` is a successful
    invocation that prints live state (ADR 0005 §contract 7).

    ``set_defaults`` is what lets that be a table row rather than a branch. Argparse leaves
    ``subcommand`` off the namespace entirely when no command word was given, so `verbs.run` would
    raise ``AttributeError`` — a traceback where a structured result belongs — on the one invocation
    most likely to be somebody's first. Two explicit ``None``s make the bare case dispatch to
    ``verbs.BARE`` through the same lookup as everything else.
    """
    parser = StructuredParser(
        prog=PROG,
        description=DESCRIPTION,
        epilog=EPILOGUE,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.set_defaults(command=None, subcommand=None)
    parser.add_argument(
        "--version",
        action="store_true",
        help="print this build's version and the commit it was built from, then exit",
    )

    commands = parser.add_subparsers(dest="command")
    flags = output_flags()

    note = commands.add_parser(verbs.NOTE, help=NOTE_HELP, description=NOTE_HELP)
    _add_note_verbs(note.add_subparsers(dest="subcommand", required=True), flags)

    config = commands.add_parser(verbs.CONFIG, help=CONFIG_HELP, description=CONFIG_HELP)
    _add_config_verbs(config.add_subparsers(dest="subcommand", required=True), flags)

    auth = commands.add_parser(verbs.AUTH, help=AUTH_HELP, description=AUTH_HELP)
    _add_auth_verbs(auth.add_subparsers(dest="subcommand", required=True), flags)

    context_group = commands.add_parser(verbs.CONTEXT, help=CONTEXT_HELP, description=CONTEXT_HELP)
    _add_context_verbs(context_group.add_subparsers(dest="subcommand", required=True), flags)

    _add_link_verbs(commands, flags)
    _add_attachment_verbs(commands, flags)
    _add_corpus_export_import_verbs(commands, flags)
    _add_workspace_verbs(commands, flags)
    _add_update_verb(commands, flags)

    return parser


def _add_note_verbs(note_commands, flags: argparse.ArgumentParser) -> None:
    """`note {list,get,create,edit,move,format,delete}`: one subparser each, all with output flags.

    ``dest="subcommand"`` is shared with the `config` group so `verbs.run` dispatches on one pair
    of attributes rather than on a per-group name it would have to know in advance.

    **`move` is a separate word over the same request as `edit --path`** (ADR 0008: moving a note
    *is* a `PATCH` to one column). It earns the word because "move this note" is the sentence a
    person says and `edit --path` is the sentence a schema says, and because the alternative reading
    — that a move needs its own endpoint and link rewriting — is precisely the one ADR 0008 exists
    to refuse. What keeps the sugar honest is that `KayaClient.move_note` delegates to
    ``update_note`` rather than making its own call, so there is no second request shape for anybody
    to later "back properly" with a second route.
    """
    listing = note_commands.add_parser(
        verbs.LIST,
        parents=[flags],
        help="list the notes you own, newest first (paged), or search them with --q",
        description="List the notes you own, newest first. --q searches title and body.",
    )
    listing.add_argument(
        QUERY_FLAG,
        default=None,
        metavar="TERM",
        help=(
            "search title and body, ranked by relevance (KAN-558); omit to list every note. "
            'Operators: path:x, title:x (and -path:x), "exact phrase", -word. '
            "A present but blank term is refused (400)"
        ),
    )
    listing.add_argument(
        LIMIT_FLAG,
        type=context.positive_limit,
        default=None,
        metavar="N",
        help="page size, 1-200 (the API's default is 50) (KAY-140)",
    )
    listing.add_argument(
        CURSOR_FLAG,
        default=None,
        metavar="CURSOR",
        help="continue after the `next_cursor` a previous page printed; pass the same --q",
    )

    _add_container_filter(listing)

    get = note_commands.add_parser(
        verbs.GET,
        parents=[flags],
        help="read one note by NOTE-n, note-n or n",
        description="Read one note. The identifier is passed to the API untouched (ADR 0008).",
    )
    get.add_argument("ref", help=REF_HELP)
    get.add_argument(
        SECTION_FLAG,
        default=None,
        metavar="HEADING",
        help="only this heading's section (see `note outline`); unknown heading is exit 2",
    )

    outline = note_commands.add_parser(
        verbs.OUTLINE,
        parents=[flags],
        help="a note's heading map: line, level and text of each heading",
        description=(
            "List a note's headings (KAY-220), so you can read one section with "
            "`note get --section` instead of the whole page. Read-only."
        ),
    )
    outline.add_argument("ref", help=REF_HELP)

    create = note_commands.add_parser(
        verbs.CREATE,
        parents=[flags],
        help="create a note from a title, and optionally a body and a path",
        description="Create a note. The ref, the id and both timestamps are the database's.",
    )
    create.add_argument("title", help="the note's title; it is required and must not be empty")
    _add_body_flags(create)
    create.add_argument(PATH_FLAG, default=None, help="where the note filed, e.g. home/notes.md")
    create.add_argument(
        WORKSPACE_FLAG,
        type=int,
        default=None,
        metavar="ID",
        help=(
            "create the note in this workspace (ADR 0017) rather than your personal space; a plain "
            "numeric id, since a workspace has no ref of its own. 403 unless you are an editor "
            "or owner there"
        ),
    )

    edit = note_commands.add_parser(
        verbs.EDIT,
        parents=[flags],
        help="change a note's title, body and/or path",
        description="Change a note. Fields you do not name are left alone.",
    )
    edit.add_argument("ref", help=REF_HELP)
    edit.add_argument(TITLE_FLAG, default=None, help="a new title")
    _add_body_flags(edit)
    edit.add_argument(PATH_FLAG, default=None, help="a new path; the same write as `note move`")
    edit.add_argument(
        SECTION_FLAG,
        default=None,
        metavar="HEADING",
        help=(
            "replace only this heading's section with --body (the heading stays); the note is "
            "read first and the write is guarded by what was read (KAY-220)"
        ),
    )
    edit.add_argument(
        PRECONDITION_FLAG,
        default=None,
        metavar="TIMESTAMP",
        help=(
            "the updated_at you read, echoed back: the write is refused with a 409 if the note "
            "has changed since (ADR 0009). Omit it for a plain overwrite"
        ),
    )

    append = note_commands.add_parser(
        verbs.APPEND,
        parents=[flags],
        help="append text to a note, or to the end of one section",
        description=(
            "Add --body or --body-file text at the end of the note, or of --section's section "
            "(KAY-220). The note is read first and the write is guarded by what was read, so a "
            "concurrent edit is a 409 rather than a lost update."
        ),
    )
    append.add_argument("ref", help=REF_HELP)
    _add_body_flags(append)
    append.add_argument(
        SECTION_FLAG, default=None, metavar="HEADING", help="append under this heading"
    )
    append.add_argument(
        PRECONDITION_FLAG,
        default=None,
        metavar="TIMESTAMP",
        help="the updated_at you read (ADR 0009); defaults to the one the append itself read",
    )

    move = note_commands.add_parser(
        verbs.MOVE,
        parents=[flags],
        help="file a note at a new path, or move it to another workspace",
        description=(
            "Move a note. A path is one column, no link rewriting, no separate endpoint (ADR "
            "0008). --workspace ID or --personal moves it to another container (ADR 0017): "
            "owner on the source, editor or owner on the destination, links re-resolved there, "
            "ref and path kept. Nothing prompts; the flag is the confirmation."
        ),
    )
    move.add_argument("ref", help=REF_HELP)
    move.add_argument(
        "path", nargs="?", default=None, help="where to file it, e.g. archive/2026/groceries.md"
    )
    container = move.add_mutually_exclusive_group()
    container.add_argument(
        WORKSPACE_FLAG, type=int, default=None, metavar="ID", help="move it into this workspace"
    )
    container.add_argument(
        "--personal", action="store_true", help="move it back to your personal space"
    )

    format_ = note_commands.add_parser(
        verbs.FORMAT,
        parents=[flags],
        help="format a note's body (explicit; no write is ever formatted implicitly)",
        description=(
            "Format a note's markdown body. The same PATCH as `note edit`, with the server's "
            "formatter switched on (KAN-1816); no endpoint of its own, like `note move`. "
            "--check reports whether the body would change and by how many lines, and writes "
            "nothing."
        ),
    )
    format_.add_argument("ref", help=REF_HELP)
    format_.add_argument(
        CHECK_FLAG,
        action="store_true",
        help="report {changed, changed_lines} and write nothing",
    )
    format_.add_argument(
        PRECONDITION_FLAG,
        default=None,
        metavar="TIMESTAMP",
        help=(
            "the updated_at you read, echoed back: the write is refused with a 409 if the note "
            "has changed since (ADR 0009). Not valid with --check"
        ),
    )

    history = note_commands.add_parser(
        verbs.HISTORY,
        parents=[flags],
        help="list a note's versions, newest first, with who made each",
        description=(
            "Every saved version of a note's body. `version` is an oldest-first ordinal (1 is the "
            "first body); `actor` says which account and, when a token wrote it, the token's name "
            "and non-secret prefix, or `before tracking` for versions cut before actors were "
            "recorded (KAY-138). `--fields version,body` shows the bodies."
        ),
    )
    history.add_argument("ref", help=REF_HELP)

    diff = note_commands.add_parser(
        verbs.DIFF,
        parents=[flags],
        help="a unified diff between two versions (default: previous vs latest)",
        description=(
            "Diff two versions of a note by the ordinals `note history` prints. With no versions "
            "named, the previous one against the latest; with only FROM, that one against the "
            "latest. Read-only; computed from the two bodies, no endpoint behind it."
        ),
    )
    diff.add_argument("ref", help=REF_HELP)
    diff.add_argument("from_version", nargs="?", type=int, default=None, metavar="FROM")
    diff.add_argument("to_version", nargs="?", type=int, default=None, metavar="TO")

    restore_version = note_commands.add_parser(
        verbs.RESTORE_VERSION,
        parents=[flags],
        help="put an earlier version's body back, saved as a new version",
        description=(
            "Restore the body of VERSION (the ordinals `note history` prints). History is "
            "append-only: the restore is a new version, so it can itself be undone. Title and "
            "path are not versioned and stay as they are (KAY-221)."
        ),
    )
    restore_version.add_argument("ref", help=REF_HELP)
    restore_version.add_argument("number", type=int, metavar="VERSION")
    restore_version.add_argument(
        PRECONDITION_FLAG,
        default=None,
        metavar="TIMESTAMP",
        help="the updated_at you read; refused with a 409 if the note has changed (ADR 0009)",
    )

    delete = note_commands.add_parser(
        verbs.DELETE,
        parents=[flags],
        help="move a note to the trash (undo with `note restore`)",
        description=(
            "Move a note to the trash (KAY-139). It disappears from lists, search, links and "
            "graph but keeps its ref and history; `note restore <ref>` brings it back and "
            "`note purge <ref>` deletes it for good. The ref is never reused."
        ),
    )
    delete.add_argument("ref", help=REF_HELP)

    trash = note_commands.add_parser(
        verbs.TRASH,
        parents=[flags],
        help="list trashed notes, newest-trashed first",
        description="List trashed notes with when each was trashed. Paged like `note list`.",
    )
    trash.add_argument(LIMIT_FLAG, type=context.positive_limit, default=None, metavar="N")
    trash.add_argument(CURSOR_FLAG, default=None, metavar="CURSOR")
    _add_container_filter(trash)

    restore = note_commands.add_parser(
        verbs.RESTORE,
        parents=[flags],
        help="take a note out of the trash, as it was",
        description="Restore a trashed note with its ref, links and history intact.",
    )
    restore.add_argument("ref", help=REF_HELP)

    purge = note_commands.add_parser(
        verbs.PURGE,
        parents=[flags],
        help="permanently delete a trashed note",
        description=(
            "Permanently delete a note that is in the trash. A note that is not trashed is "
            "refused (exit 6). There is no undo and no --yes: name exactly one ref."
        ),
    )
    purge.add_argument("ref", help=REF_HELP)

    tree = note_commands.add_parser(
        verbs.TREE,
        parents=[flags],
        help="list one level of the folder tree: subfolders with counts, then notes",
        description=(
            "One level of the folder tree under PATH (the root when omitted): each subfolder "
            "with the number of notes beneath it, then the notes filed directly in PATH. A "
            "folder is only a view of note paths (ADR 0008). Read-only."
        ),
    )
    tree.add_argument("path", nargs="?", default=None, help="the folder to open, e.g. projects/x")
    _add_container_filter(tree)

    export = note_commands.add_parser(
        verbs.EXPORT,
        parents=[flags],
        help="write one note to a markdown file: front matter, then the body verbatim",
        description=(
            "Export one note: kaya_ref/title/path/created_at/updated_at as front matter, a `---` "
            "line, then the body exactly as stored — no [[wikilink]] rewriting, since kaya's "
            "syntax is already Obsidian-native (BREADBOARD.md R12)."
        ),
    )
    export.add_argument("ref", help=REF_HELP)
    export.add_argument(
        OUT_FLAG,
        default=None,
        metavar="PATH",
        help="where to write the file (default: <ref>.md in the current directory)",
    )

    imp = note_commands.add_parser(
        verbs.IMPORT,
        parents=[flags],
        help="create a note from a file (kaya's own export shape, or arbitrary markdown)",
        description=(
            "Create a note from a file's front matter and body. A fresh ref is always minted — "
            "kaya's ref allocator has no way to accept a caller-chosen one (a Postgres sequence, "
            "not application code) — but the file's own kaya_ref is reported back as "
            "imported_from_ref so you can see what it named. title/path/body are kept from the "
            "front matter when present; otherwise a title comes from an H1 heading or the "
            "filename, and the note is unfiled."
        ),
    )
    imp.add_argument("file", help="the markdown file to import")


def _add_link_verbs(commands, flags: argparse.ArgumentParser) -> None:
    """`links <ref>` and `backlinks <ref>` — KAN-566, and the first **top-level** verbs.

    Every other word in this parser lives under a group (`note`, `config`), so these two are the
    only rows in ``verbs.VERBS`` keyed on ``(word, None)``. That falls out of argparse rather than
    being arranged: ``dest="subcommand"`` exists only on the two groups' own subparser actions, and
    a subparser that declares none leaves the top-level ``set_defaults(subcommand=None)`` in place.
    So ``verbs.run`` dispatches these through the same table lookup as everything else, with no
    branch and no sentinel of its own.

    **Why top level rather than `note links` / `note backlinks`.** SLICES §V5 step 6 spells them
    this way, and the spelling has an argument behind it worth keeping. Putting a word under `note`
    is a claim that its positional *is* a note — that is what the group means and what
    `kaya note --help` says — and `backlinks` is the one verb here whose namespace is still open:
    SLICES §V5's demo asks for ``kaya backlinks KAN-501``, a pandan ticket ref, which ADR 0008's
    resolver refuses by design and which this card deliberately does not ship. Under `note` that
    future is a word that has to move; at the top level it is the same word accepting more.

    They carry the output flags like every other verb, from the same parent parser, so ADR 0005
    §contract 1's promise about *every* verb cannot be broken by a verb added outside a group.
    """
    links = commands.add_parser(
        verbs.LINKS,
        parents=[flags],
        help="list the wikilinks in a note's body, resolved where they can be",
        description=(
            "List a note's outbound [[wikilinks]]. A card or epic is resolved against pandan with "
            "your own token; one that cannot be resolved is reported unresolved, never as an error."
        ),
    )
    links.add_argument("ref", help=REF_HELP)

    backlinks = commands.add_parser(
        verbs.BACKLINKS,
        parents=[flags],
        help="list the notes whose body links to this one",
        description=(
            "List the notes linking to this one. Answered from kaya's own database, so it works "
            "with pandan down, and a rename of the target does not break an existing link."
        ),
    )
    backlinks.add_argument("ref", help=REF_HELP)

    mentions = commands.add_parser(
        verbs.MENTIONS,
        parents=[flags],
        help="list the notes that cite a Pandan card or epic",
        description=(
            "List the notes whose body contains [[KAN-12]] or [[EPIC-3]], among notes you can "
            "read. Answered from kaya's own database, so it works with pandan down."
        ),
    )
    mentions.add_argument("target", help="a card or epic reference, e.g. KAN-12 or EPIC-3")


def _add_attachment_verbs(commands, flags: argparse.ArgumentParser) -> None:
    """`attach`, `attachments`, `attachment-get`, `attachment-delete` (KAY-229).

    Four top-level single words rather than an `attach` group: a group's `list`/`get`/`delete`
    would repeat the three words `note` already owns, which `mcp/tests/test_cli_parity.py` refuses
    (it keys the subparsers on the bare word). Same reasoning as `export-all` and `workspace-get`.
    """
    attach = commands.add_parser(
        verbs.ATTACH,
        parents=[flags],
        help="upload a file to a note and print the markdown to reference it",
        description=(
            "Upload FILE as an attachment of a note. The note's body is not changed: the "
            "`markdown` column is the reference to put in it (an image for a picture, a link "
            "otherwise), for example with `kaya note append`. Needs write access to the note."
        ),
    )
    attach.add_argument("ref", help=REF_HELP)
    attach.add_argument("file", help="the file to upload")

    listing = commands.add_parser(
        verbs.ATTACHMENTS,
        parents=[flags],
        help="list a note's attachments",
        description="List a note's attachments, oldest first.",
    )
    listing.add_argument("ref", help=REF_HELP)

    get = commands.add_parser(
        verbs.ATTACHMENT_GET,
        parents=[flags],
        help="download one attachment to a file",
        description="Download an attachment by the id `attachments` lists.",
    )
    get.add_argument("ref", help=REF_HELP)
    get.add_argument("attachment_id", type=int, help="the attachment's id")
    get.add_argument(
        OUT_FLAG,
        default=None,
        metavar="PATH",
        help="where to write it (default: the file's own name in the current directory)",
    )

    delete = commands.add_parser(
        verbs.ATTACHMENT_DELETE,
        parents=[flags],
        help="delete one attachment",
        description=(
            "Delete an attachment's file. Links to it in the note body are left as they are. "
            "Needs write access to the note; there is no confirmation prompt."
        ),
    )
    delete.add_argument("ref", help=REF_HELP)
    delete.add_argument("attachment_id", type=int, help="the attachment's id")


ROLE_CHOICES = ("viewer", "editor", "owner")
"""ADR 0017's three roles, for `--help` and an early usage error. The API owns the rule
(`VALID_ROLES`); this is only the spelling argparse needs to list them."""


def _add_container_filter(parser: argparse.ArgumentParser) -> None:
    """``--workspace ID`` | ``--personal`` on a list read (KAY-175): one container instead of every
    note you can read. Neither flag is today's behaviour."""
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        WORKSPACE_FLAG, type=int, default=None, metavar="ID", help="only this workspace's notes"
    )
    group.add_argument(
        "--personal", action="store_true", help="only your personal notes (no workspace)"
    )


WORKSPACE_ID_HELP = "the workspace's numeric id (it has no ref); see `workspaces`"
USER_ID_HELP = "the member's account id (a uuid), as `members` prints it"


def _add_update_verb(commands, flags: argparse.ArgumentParser) -> None:
    """`update [--check]`: self-update of a release binary, CLI-only (see `verbs.UPDATE`)."""
    update = commands.add_parser(
        verbs.UPDATE,
        parents=[flags],
        help="replace this release binary with the latest release, after verifying its checksum",
        description=(
            "Download the latest release, verify it against the release's SHA256SUMS, and replace "
            "this executable. Refused (exit 2) for a source checkout or uv tool install, on "
            "anything but Linux x86_64, and for a release with no SHA256SUMS."
        ),
    )
    update.add_argument(
        "--check",
        action="store_true",
        help="only report current vs latest; exit 0 if current, 7 if a newer release exists",
    )


def _add_workspace_verbs(commands, flags: argparse.ArgumentParser) -> None:
    """KAY-175's workspace and member verbs: flat top-level words, see `verbs.WORKSPACES`."""
    commands.add_parser(
        verbs.WORKSPACES,
        parents=[flags],
        help="list the workspaces you belong to, with your role in each",
        description="List your workspaces (ADR 0017). `role` is yours: viewer, editor or owner.",
    )

    get = commands.add_parser(
        verbs.WORKSPACE_GET,
        parents=[flags],
        help="show one workspace",
        description="Show one workspace you belong to. A workspace you are not in is a 404.",
    )
    get.add_argument("workspace_id", type=int, metavar="ID", help=WORKSPACE_ID_HELP)

    create = commands.add_parser(
        verbs.WORKSPACE_CREATE,
        parents=[flags],
        help="create a workspace; you become its owner",
        description="Create a workspace. You are its first owner.",
    )
    create.add_argument("name", help="the workspace's name")

    delete = commands.add_parser(
        verbs.WORKSPACE_DELETE,
        parents=[flags],
        help="delete an empty workspace (owner only)",
        description="Delete a workspace. A 409 if it still holds notes; move or delete them first.",
    )
    delete.add_argument("workspace_id", type=int, metavar="ID", help=WORKSPACE_ID_HELP)

    members = commands.add_parser(
        verbs.MEMBERS,
        parents=[flags],
        help="list a workspace's members and their roles",
        description="List the members of a workspace you belong to.",
    )
    members.add_argument("workspace_id", type=int, metavar="ID", help=WORKSPACE_ID_HELP)

    add = commands.add_parser(
        verbs.MEMBER_ADD,
        parents=[flags],
        help="add a member by email or account id (owner only)",
        description="Add an existing kaya account to a workspace. Give --email or --user-id.",
    )
    add.add_argument("workspace_id", type=int, metavar="ID", help=WORKSPACE_ID_HELP)
    add.add_argument("role", choices=ROLE_CHOICES, help="their role")
    who = add.add_mutually_exclusive_group(required=True)
    who.add_argument(EMAIL_FLAG, default=None, help="the account's email")
    who.add_argument(USER_ID_FLAG, default=None, help=USER_ID_HELP)

    role = commands.add_parser(
        verbs.MEMBER_ROLE,
        parents=[flags],
        help="change a member's role (owner only)",
        description="Change a member's role. A 409 if it would leave the workspace with no owner.",
    )
    role.add_argument("workspace_id", type=int, metavar="ID", help=WORKSPACE_ID_HELP)
    role.add_argument("user_id", metavar="USER", help=USER_ID_HELP)
    role.add_argument("role", choices=ROLE_CHOICES, help="their new role")

    remove = commands.add_parser(
        verbs.MEMBER_REMOVE,
        parents=[flags],
        help="remove a member; removing yourself is how you leave",
        description=(
            "Remove a member (owner only), or yourself with your own account id to leave. A 409 "
            "if it would leave the workspace with no owner."
        ),
    )
    remove.add_argument("workspace_id", type=int, metavar="ID", help=WORKSPACE_ID_HELP)
    remove.add_argument("user_id", metavar="USER", help=USER_ID_HELP)

    leave = commands.add_parser(
        verbs.MEMBER_LEAVE,
        parents=[flags],
        help="leave a workspace",
        description=(
            "Remove your own membership: `whoami`, then `member-remove` on your id. A 409 if you "
            "are the last owner; promote someone else first."
        ),
    )
    leave.add_argument("workspace_id", type=int, metavar="ID", help=WORKSPACE_ID_HELP)

    commands.add_parser(
        verbs.WHOAMI,
        parents=[flags],
        help="show your account id and email",
        description="Show the account behind the credential.",
    )


def _add_corpus_export_import_verbs(commands, flags: argparse.ArgumentParser) -> None:
    """`export-all <dir>` and `import-all <dir>` — R12's corpus verbs (KAN-1062/1063).

    Top level, like `links`/`backlinks`: a positional here would name a *directory*, not a note,
    so grouping either word under `note` would make the same false claim `links`' docstring argues
    against for a pandan ticket ref.

    **Not spelled `export`/`import`.** BREADBOARD.md's R12 table originally drafted these as
    `kaya export --all <dir>` and `kaya import --dir <path>` — a top-level verb sharing a bare word
    with the single-note `note export`/`note import` subcommands. `mcp/tests/test_cli_parity.py`'s
    `declared_flags` reader keys `__main__.py`'s subparsers on that bare word alone (a word's
    subparser is built in a helper that never sees its parent's group), so two `add_parser` calls
    sharing one word is unsound for it and it refuses by design rather than silently merging two
    verbs' flags — exactly what adding `export`/`import` as top-level words here would have
    triggered. `export-all`/`import-all` are single, self-describing words instead, which is also
    why neither takes the draft's `--all` marker flag: the word already answers "which subset".
    """
    export = commands.add_parser(
        verbs.EXPORT_ALL,
        parents=[flags],
        help="write every note you own to an Obsidian-vault-compatible directory",
        description=(
            "Export every note you own, one file per note at its path, into <dir> (created if it "
            "does not exist)."
        ),
    )
    export.add_argument("directory", help="the directory to write into")

    imp = commands.add_parser(
        verbs.IMPORT_ALL,
        parents=[flags],
        help="create a note from every markdown file under a directory",
        description=(
            "Walk <dir> recursively for *.md files and import each one (`note import`'s rules, "
            "per file). [[Title]] links are resolved against the whole batch as it is created — a "
            "link named before its target has been walked is unresolved until the target is "
            "created, the same reconciliation an ordinary edit already gets (KAN-563), so files "
            "may be imported in any order."
        ),
    )
    imp.add_argument("directory", help="the directory to walk")


def _add_body_flags(verb: argparse.ArgumentParser) -> None:
    """``--body`` or ``--body-file``, never both.

    Two spellings because a note body is prose. Short bodies belong on the command line; anything
    with a blank line, a leading dash or a few paragraphs in it belongs in a file, and a CLI that
    offered only the first would push people into quoting heredocs. Mutually exclusive rather than
    "the last one wins", because two sources for one field is the sort of ambiguity that gets
    resolved differently by the person writing the script and the person reading it.

    There is no ``-`` for the standard input; `parsing.resolve_body` says why, and the shell's own
    ``/dev/stdin`` covers it without a line of code here.
    """
    body = verb.add_mutually_exclusive_group()
    body.add_argument(BODY_FLAG, default=None, help='the note body; "" clears it')
    body.add_argument(
        BODY_FILE_FLAG,
        default=None,
        metavar="PATH",
        help="read the note body from this file, decoded as UTF-8",
    )


def _add_config_verbs(config_commands, flags: argparse.ArgumentParser) -> None:
    """`config {set,show,path}` — the local configuration, and no session behind any of them.

    They carry the output flags like every other verb, because ADR 0005 §contract 1 is a promise
    about *every* verb and `config show --format json` is exactly what a provisioning script wants.

    ``set`` has flags for ``api_url`` and ``token`` and deliberately **none** for
    ``max_text_chars``: it is a preference a person tunes once by hand, and giving every key a flag
    is how a config file becomes a second CLI. That is also what makes this card's trap real — see
    `kaya_client.config.write_settings` for the merge that keeps a hand-set key alive.

    ``--token`` puts a credential in argv, which is visible in shell history and, briefly, to
    ``ps``. It is offered anyway because the alternative for someone who wants a persistent
    credential is hand-editing JSON, and a config file people edit by hand is a config file people
    corrupt. The file is written ``0o600``. ``KAYA_TOKEN`` remains the spelling that never touches
    the disk, and it wins over the file, so a shell that exports it is unaffected by whatever is
    stored.
    """
    setting = config_commands.add_parser(
        verbs.SET,
        parents=[flags],
        help="write settings to the config file, preserving the keys it does not name",
        description="Write settings to the config file. Existing keys are preserved.",
    )
    setting.add_argument(API_URL_FLAG, default=None, help="the kaya deployment to talk to")
    setting.add_argument(
        TOKEN_FLAG,
        default=None,
        help=(
            "a kaya_pat_… token (or use `kaya auth login`); "
            "stored in a 0600 file and never printed back"
        ),
    )

    config_commands.add_parser(
        verbs.SHOW,
        parents=[flags],
        help="print the effective settings and where each came from (the token is redacted)",
        description="Print the effective settings. The token is reported as set/not set, never "
        "as a value or a fragment of one.",
    )

    config_commands.add_parser(
        verbs.PATH,
        parents=[flags],
        help="print the config file's path, whether or not it exists yet",
        description="Print the config file's path, and whether it exists.",
    )


def _add_auth_verbs(auth_commands, flags: argparse.ArgumentParser) -> None:
    """`auth {login,logout,check}` (ADR 0013, KAN-1743): RFC 8628 device-flow login against kaya's
    own authorization server (ADR 0012), so onboarding an agent needs no hand-carried secret and no
    Tokens UI visit at all. **Not `auth status`**, despite ADR 0013's own wording — see
    `kaya_cli.verbs.CHECK`'s docstring for the word collision that forced the rename.

    `login` is the one verb here with a flag of its own: `--scope`, the same
    `read`/`write`/`write-no-delete` choice `config set --token` has no opinion about but
    `POST /api/v1/tokens` already accepts (ADR 0012,
    KAN-1739) — mirrored here because a device-flow-minted token is still a token, and the consent
    screen shows exactly what was requested before a human approves it.
    """
    login = auth_commands.add_parser(
        verbs.LOGIN,
        parents=[flags],
        help="sign in via a browser (RFC 8628 device flow) and store the minted token",
        description=(
            "Start a device-flow login: prints a link and a short code, opens a browser, and "
            "polls until a human approves or denies it there. On approval the minted kaya_pat_… "
            "is written straight to the config file and never printed."
        ),
    )
    login.add_argument(
        "--scope",
        choices=("read", "write", "write-no-delete"),
        default="write",
        help="access to request: write (default), write-no-delete (no deletes) or read",
    )
    login.add_argument(
        "--workspace",
        dest="workspace_ids",
        type=int,
        action="append",
        metavar="ID",
        help=(
            "limit the token to this workspace (ADR 0020); repeat for several. The consent screen "
            "pre-selects them and you may narrow further. A token can only lose access this way"
        ),
    )
    login.add_argument(
        "--personal-only",
        action="store_true",
        help="limit the token to your personal notes: no workspace at all",
    )
    login.add_argument(
        "--no-personal",
        action="store_true",
        help="keep your personal notes out of the token's reach (needs --workspace)",
    )

    auth_commands.add_parser(
        verbs.LOGOUT,
        parents=[flags],
        help="remove the stored token from the config file",
        description=(
            "Remove the stored token from the config file. Safe to run when already logged out; "
            "cannot revoke a token set via KAYA_TOKEN in the environment."
        ),
    )

    auth_commands.add_parser(
        verbs.CHECK,
        parents=[flags],
        help="report whether a token is configured, and where it would come from",
        description="Read-only: is a token configured, and from the environment or the file?",
    )


def _add_context_verbs(context_commands, flags: argparse.ArgumentParser) -> None:
    """`context {install,uninstall,status,print}` — R18/KAN-1198's ambient `SessionStart` hook, plus
    KAN-1200's packaged skill riding along on `install`/`uninstall`/`status`.

    See `kaya_cli.context`'s module docstring for the hook mechanism (mirroring pandan V48/KAN-431's
    `pandan_cli/context.py`) and for why the fourth word is `print` rather than pandan's own `show`
    (kaya already has `config show`, and `mcp/tests/test_cli_parity.py`'s reader refuses two verbs
    sharing a bare word). `--no-skill`/`--force-skill` (on `install`) and `--keep-skill` (on
    `uninstall`) mirror pandan's own flags of the same names, over `kaya_cli.context`'s
    `compare_skill`/`_install_skill`/`_uninstall_skill`.

    All four carry the output flags like every other verb (ADR 0005 §contract 1), including
    `print --hook` — whose parser still accepts `--format`/`--fields`/`--full`, even though `--hook`
    mode ignores them entirely, because the parser cannot know which mode a caller chose until
    `main` reads `args.hook`. See `context.run_hook`'s docstring for why that mode bypasses
    `render()` regardless of what was asked for.
    """
    install = context_commands.add_parser(
        verbs.INSTALL,
        parents=[flags],
        help=f"add the {context.HOOK_EVENT} hook to settings.json (idempotent)",
        description=(
            "Add (or update) a Claude Code SessionStart hook that runs `kaya context print "
            "--hook` at the start of every session, giving an agent your recent notes before it "
            "has to ask. Refuses to touch settings.json at all if KAYA_TOKEN is not configured."
        ),
    )
    _add_context_settings_arg(install)
    install.add_argument(
        "--exec",
        metavar="PATH",
        help=(
            "the kaya executable the hook should run (default: the one running this command — "
            "never a `kaya` found on $PATH, which may be stale)"
        ),
    )
    install.add_argument(
        "--timeout",
        type=context.positive_seconds,
        default=context.HOOK_TIMEOUT_SECONDS,
        metavar="SECONDS",
        help=(
            f"wall-clock budget for the hook's own API call (default "
            f"{context.HOOK_TIMEOUT_SECONDS:g}s). Kept small on purpose: a session hook is "
            "awaited, and kaya's own client timeout is tuned for a cold backend, not for a hook "
            "(see kaya_cli.context's module docstring)"
        ),
    )
    install.add_argument(
        "--limit",
        type=context.positive_limit,
        default=context.DEFAULT_NOTE_LIMIT,
        metavar="N",
        help=f"max notes in the ambient block (default {context.DEFAULT_NOTE_LIMIT})",
    )
    install.add_argument(
        "--no-skill",
        action="store_true",
        help="install the hook only; don't lay down the packaged kaya skill (KAN-1200)",
    )
    install.add_argument(
        "--force-skill",
        action="store_true",
        help="overwrite a locally modified ~/.claude/skills/kaya/SKILL.md",
    )

    uninstall = context_commands.add_parser(
        verbs.UNINSTALL,
        parents=[flags],
        help="remove the hook (and the skill, if unmodified) — idempotent, needs no configuration",
        description="Remove the SessionStart hook. Safe to run whether or not kaya is configured.",
    )
    _add_context_settings_arg(uninstall)
    uninstall.add_argument(
        "--keep-skill", action="store_true", help="leave the installed skill in place"
    )

    status = context_commands.add_parser(
        verbs.STATUS,
        parents=[flags],
        help="report whether the hook is installed and whether kaya is configured",
        description="Read-only: is the hook installed, and is a token configured?",
    )
    _add_context_settings_arg(status)

    print_ = context_commands.add_parser(
        verbs.PRINT,
        parents=[flags],
        help="print the ambient block (plain), or the hook's JSON envelope with --hook",
        description=(
            "Print the caller's recent notes as the SessionStart hook would see them. Without "
            "--hook this goes through the normal --format/--fields/--full pipeline; with --hook "
            "it always exits 0 and prints exactly one JSON envelope, whatever else failed."
        ),
    )
    print_.add_argument(
        "--hook",
        action="store_true",
        help=(
            f"emit the {context.HOOK_EVENT} JSON envelope and soft-fail: always exit 0, never "
            "print anything but a valid envelope on stdout"
        ),
    )
    print_.add_argument(
        "--timeout",
        type=context.positive_seconds,
        default=context.HOOK_TIMEOUT_SECONDS,
        metavar="SECONDS",
        help="wall-clock budget for --hook's own API call (ignored without --hook)",
    )
    print_.add_argument(
        "--limit",
        type=context.positive_limit,
        default=context.DEFAULT_NOTE_LIMIT,
        metavar="N",
        help=f"max notes shown (default {context.DEFAULT_NOTE_LIMIT})",
    )


def _add_context_settings_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--settings",
        metavar="PATH",
        help=(
            "settings.json to operate on (default: ~/.claude/settings.json, or "
            "$CLAUDE_CONFIG_DIR/settings.json). Use .claude/settings.json for a project-scoped "
            "install"
        ),
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Parse argv, do the thing, return the process exit code.

    Returns an int rather than calling ``sys.exit`` so the exit code is a value a test can assert
    on without catching ``SystemExit`` — and so ADR 0005's table has exactly one place it is read
    from. ``argv`` defaults to ``sys.argv[1:]`` at call time; passing ``[]`` and passing nothing are
    therefore different, which is what lets a test drive a bare invocation without touching the real
    argv.
    """
    parser = build_parser()
    argv = sys.argv[1:] if argv is None else argv
    fmt: str = Format.HUMAN

    try:
        args = parser.parse_args(list(argv))
        fmt = resolve_format(args)

        if args.version:
            print(version_string())
            return EXIT_OK

        # `kaya context print --hook` (R18/KAN-1198) is handled here, before `verbs.run`/`render`,
        # the same place `--version` is — and for the same reason: it is not a payload this
        # package's one `render()` call formats. `getattr` rather than `args.hook` because only
        # `context print`'s subparser declares the flag at all; every other invocation's namespace
        # simply lacks it, and `False` is the correct default for "this could not possibly be hook
        # mode". `context.run_hook` never raises and never returns non-zero — see its own
        # docstring for why bypassing `report()`'s exit-code table here is the point, not a bug.
        if getattr(args, "hook", False):
            return context.run_hook(args)

        # KAN-549's banner, built **before** the request and printed **after** it — the only two
        # things about these two lines that matter.
        #
        # Before, because `overview` needs nothing from the payload and a banner assembled beside
        # the render would read as though it might. After, because the print below is the only
        # statement that writes to stdout on the success path: a banner emitted eagerly would still
        # be on stdout when `verbs.run` raised, so `kaya` with no token would put three lines of
        # prose above `failures.report`'s structured row, and an agent reading stdout would have to
        # skip them to find the answer. ADR 0005 §contract 7's "a structured auth error, not a stack
        # trace" is about what the caller can *parse*, and prose in front of the row is the same
        # defect in a politer form.
        #
        # A tuple rather than a string, so the empty case contributes nothing at all to the `print`
        # below instead of an empty block the separator would still be applied to.
        bare = args.command is None
        banner = (overview(PROG, __version__, executable_path()),) if bare else ()
        if bare and fmt == Format.HUMAN and (line := update_notice_line()):
            banner = (f"{banner[0]}\n{line}",)

        # Resolved from the payload, **after** the verb, and only when there is prose to cut. It
        # was eager here until KAN-551's review, and the bug that caused is worth writing down
        # because it is the kind a reviewer meets and an author does not.
        #
        # A `max_text_chars` the resolver cannot parse is exit `2` with a message telling the
        # caller to fix "the config file" — and an eager call made *every* verb pay for it,
        # including `config path`, whose entire job is to answer "which config file?". The user was
        # locked out of their own configuration by a message naming a thing only the refused verb
        # could have found. Under KAN-547's environment-only tier it was unreachable, because the
        # bad value was in the caller's own shell where they could already see it; the file tier is
        # what turned it into a trap.
        #
        # The guard is a fact about the payload rather than a list of verb names, so a verb added
        # later inherits it. `prose_fields` is empty for exactly the payloads truncation would
        # leave alone — `truncate` returns those untouched at any limit — which is why
        # `NO_TEXT_LIMIT` here is not a behaviour choice: there is nothing for the number to do.
        #
        # What this gives up is the old comment's "without having spent a request first": a
        # `note list` against a bad limit now makes its request before refusing. That was the
        # weaker half of the trade — the refusal is identical and the request is a read — and it
        # bought nothing at all for the verbs that never truncate.
        payload = verbs.run(args)
        text_limit = resolve_text_limit(args) if payload.prose_fields else NO_TEXT_LIMIT
        rendered = render(payload, fields=resolve_fields(args), text_limit=text_limit, fmt=fmt)
        # `render` is still called exactly once in this package, with `banner` empty for every verb
        # — `tests/test_bare_invocation.py` asserts the count over this file's AST. `BLOCK_GAP` is
        # `kaya_client`'s own separator, imported rather than spelled `"\n\n"` here, because how far
        # apart two blocks of a human render sit is a formatting decision and this package does not
        # make those.
        print(*banner, rendered, sep=BLOCK_GAP)
        return EXIT_OK
    except ParserExit as ended:
        # `--help`, and nothing else today. Argparse has already printed; there is no failure to
        # report and no error object it would be honest to emit.
        return ended.status
    except KayaError as failure:
        return report(failure, fmt=fmt)


if __name__ == "__main__":  # pragma: no cover - exercised via the console script
    sys.exit(main(sys.argv[1:]))
