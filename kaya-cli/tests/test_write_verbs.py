"""`note {create,edit,move,delete}` end to end: argv → parser → verb → client → stdout → exit code.

Everything below the socket is the shipped code path. What this file is about is that the CLI added
**no opinion** between the two — the ref it was given, the fields it was told about and the
precondition it was handed all reach the API unchanged, and the payload comes back through
``render`` with nothing this package formatted itself.
"""

import json

import httpx
import pytest
from conftest import ENTITY_HELP, GROCERIES

from kaya_cli.__main__ import main

PRECISE = "2026-08-09T11:02:33.123456+00:00"

CONFLICT = {
    "error": {
        "code": "note_conflict",
        "message": "NOTE-12 has changed since you read it. Nothing was written.",
        "attempted": {**GROCERIES, "body": "mine"},
        "stored": {**GROCERIES, "body": "theirs"},
    }
}

MALFORMED_REF = {
    "error": {
        "code": "invalid_note_ref",
        "message": "not a note reference",
        "ref": "#NOTE-12",
    }
}


def body_of(request: httpx.Request) -> dict:
    return json.loads(request.content)


# ------------------------------------------------------------------------------ create


def test_create_posts_the_title(capsys, answering) -> None:
    seen = answering(201, GROCERIES)

    assert main(["note", "create", "Groceries"]) == 0
    assert (seen[0].method, seen[0].url.path) == ("POST", "/api/v1/notes")
    assert body_of(seen[0]) == {"title": "Groceries"}
    assert capsys.readouterr().out.startswith("ref         NOTE-12")


def test_create_takes_a_body_and_a_path(answering) -> None:
    seen = answering(201, GROCERIES)
    main(["note", "create", "Groceries", "--body", "milk", "--path", "home/groceries.md"])

    assert body_of(seen[0]) == {"title": "Groceries", "body": "milk", "path": "home/groceries.md"}


def test_create_reads_a_body_from_a_file(answering, tmp_path) -> None:
    """A note body is prose: long, multi-line, and quite likely to start with a dash. A path is how
    argv carries one, and reading it is the whole of what this package does with it."""
    note = tmp_path / "note.md"
    note.write_text("# Groceries\n\n- milk\n- eggs\n", encoding="utf-8")
    seen = answering(201, GROCERIES)

    assert main(["note", "create", "Groceries", "--body-file", str(note)]) == 0
    assert body_of(seen[0])["body"] == "# Groceries\n\n- milk\n- eggs\n"


def test_a_body_file_that_is_not_there_is_a_usage_error(capsys, answering) -> None:
    answering(201, GROCERIES)

    assert main(["note", "create", "Groceries", "--body-file", "/nope/missing.md"]) == 2
    assert capsys.readouterr().out.startswith("error\tusage\t")


def test_a_body_and_a_body_file_together_are_refused(capsys) -> None:
    """Two sources for one field is the sort of ambiguity resolved differently by the person writing
    the script and the person reading it, so the parser refuses rather than picking one."""
    assert main(["note", "create", "Groceries", "--body", "x", "--body-file", "y"]) == 2
    assert "not allowed with" in capsys.readouterr().err


def test_create_without_a_title_is_a_usage_error(capsys) -> None:
    assert main(["note", "create"]) == 2
    assert "title" in capsys.readouterr().err


def test_create_with_a_workspace_sends_the_id(answering) -> None:
    """ADR 0017. A plain numeric id: a workspace has no ref of its own to spell instead."""
    seen = answering(201, {**GROCERIES, "workspace_id": 501})

    assert main(["note", "create", "Groceries", "--workspace", "501"]) == 0
    assert body_of(seen[0]) == {"title": "Groceries", "workspace_id": 501}


def test_a_non_numeric_workspace_is_a_usage_error(capsys) -> None:
    assert main(["note", "create", "Groceries", "--workspace", "platform"]) == 2
    assert "--workspace" in capsys.readouterr().err


def test_omitting_workspace_sends_the_pre_workspace_request(answering) -> None:
    seen = answering(201, GROCERIES)
    main(["note", "create", "Groceries"])

    assert "workspace_id" not in body_of(seen[0])


# -------------------------------------------------------------------------------- edit


def test_edit_patches_only_what_it_was_told_about(answering) -> None:
    seen = answering(200, GROCERIES)
    main(["note", "edit", "NOTE-12", "--title", "Shopping"])

    assert (seen[0].method, seen[0].url.path) == ("PATCH", "/api/v1/notes/NOTE-12")
    assert body_of(seen[0]) == {"title": "Shopping"}


def test_edit_with_nothing_to_change_is_a_usage_error_and_sends_nothing(capsys, answering) -> None:
    """The API would take it as a legal no-op and answer `200` — a write reporting success for an
    edit nobody made, which is the failure an agent cannot detect."""
    seen = answering(200, GROCERIES)

    assert main(["note", "edit", "NOTE-12"]) == 2
    assert seen == []
    assert capsys.readouterr().out.startswith("error\tusage\t")


def test_the_precondition_reaches_the_api_to_the_microsecond(answering) -> None:
    """ADR 0009 compares exactly, so a round trip that lost one microsecond would refuse every
    correct write. Nothing between argv and the wire parses this value."""
    seen = answering(200, GROCERIES)
    main(["note", "edit", "NOTE-12", "--body", "new", "--if-updated-at", PRECISE])

    assert body_of(seen[0])["if_updated_at"] == PRECISE


def test_omitting_the_precondition_is_a_plain_overwrite(answering) -> None:
    """Opt-in *by specification* (ADR 0009): the key must be absent, not null, and there is no
    ``--force`` because not passing the flag already spells the unguarded write."""
    seen = answering(200, GROCERIES)
    main(["note", "edit", "NOTE-12", "--body", "new"])

    assert "if_updated_at" not in body_of(seen[0])


def test_a_stale_precondition_prints_a_conflict_a_caller_can_act_on(capsys, answering) -> None:
    """The `409` carries two whole notes and they survive to stdout unflattened, so "keep mine /
    keep theirs" is a decision the caller can make from one command's output.

    Exit `6` since KAN-724, where it used to be the unmapped `1` this test asserted and ADR 0005
    §contract 4 gained a row for `409`. The number is what makes the two notes reachable: a script
    reading `1` has to treat the command as "kaya failed", so it either abandons a conflict it could
    have merged from this very output or retries the same stale precondition forever.
    """
    answering(409, CONFLICT)

    assert main(["note", "edit", "NOTE-12", "--body", "mine", "--if-updated-at", PRECISE]) == 6
    row = capsys.readouterr().out
    assert row.startswith("error\tnote_conflict\t")

    answering(409, CONFLICT)
    main(["note", "edit", "NOTE-12", "--body", "mine", "--if-updated-at", PRECISE, "--json"])
    reported = json.loads(capsys.readouterr().out)["error"]

    assert reported["attempted"]["body"] == "mine"
    assert reported["stored"]["body"] == "theirs"


# -------------------------------------------------------------------------------- move


def test_move_is_the_same_request_as_editing_the_path(answering) -> None:
    """ADR 0008: moving a note *is* a `PATCH` to one column, so `move` is a word and not a route."""
    moved = answering(200, GROCERIES)
    main(["note", "move", "NOTE-12", "archive/2026.md"])
    move_request = moved[0]

    edited = answering(200, GROCERIES)
    main(["note", "edit", "NOTE-12", "--path", "archive/2026.md"])
    edit_request = edited[-1]

    assert move_request.method == edit_request.method
    assert move_request.url.raw_path == edit_request.url.raw_path
    assert move_request.content == edit_request.content


def test_move_needs_a_path_or_a_container(capsys, answering) -> None:
    answering(200, GROCERIES)
    assert main(["note", "move", "NOTE-12"]) == 2
    assert "nothing to change" in capsys.readouterr().out


def test_move_to_a_workspace_sends_the_id_and_no_prompt(answering) -> None:
    seen = answering(200, {"ref": "NOTE-12", "workspace_id": 4})
    assert main(["note", "move", "NOTE-12", "--workspace", "4"]) == 0
    assert json.loads(seen[0].content) == {"workspace_id": 4}


def test_move_to_personal_sends_an_explicit_null(answering) -> None:
    seen = answering(200, {"ref": "NOTE-12", "workspace_id": None})
    assert main(["note", "move", "NOTE-12", "--personal"]) == 0
    assert json.loads(seen[0].content) == {"workspace_id": None}


def test_move_refuses_both_containers(capsys) -> None:
    assert main(["note", "move", "NOTE-12", "--workspace", "4", "--personal"]) == 2


def test_move_has_no_precondition_flag() -> None:
    """A precondition on a path-only write is accepted and *ignored* by the API by design
    (`NoteUpdate.guards_the_body`), so offering the flag would offer a guarantee that is not there.
    """
    assert main(["note", "move", "NOTE-12", "x.md", "--if-updated-at", PRECISE]) == 2


# ------------------------------------------------------------------------------ delete


def test_delete_calls_the_route_and_says_so(capsys, answering) -> None:
    """A `204` has no body. Printing nothing would emit the empty string, which is indistinguishable
    from a crashed pipe — the argument `no notes` already exists for."""
    seen = answering(204, {})

    assert main(["note", "delete", "NOTE-12"]) == 0
    assert (seen[0].method, seen[0].url.path) == ("DELETE", "/api/v1/notes/NOTE-12")
    expected = f"ref      NOTE-12\ndeleted  true\n\n{ENTITY_HELP}\n"
    assert capsys.readouterr().out == expected


def test_delete_is_structured_for_a_script(capsys, answering) -> None:
    answering(204, {})
    main(["note", "delete", "12", "--json"])

    assert json.loads(capsys.readouterr().out) == {"ref": "12", "deleted": True}


def test_delete_takes_no_confirmation_flag(capsys, answering) -> None:
    """**Decided, not overlooked.** ADR 0005 §contract 9 forbids prompting, so the only available
    confirmation is a flag — and a flag that must always be passed is a prefix, not a confirmation:
    it does not catch the mistake it would exist for, which is typing the wrong ref. The blast
    radius is exactly one explicitly named note; there is no glob, no `--all`, no filtered delete.
    The day a bulk form arrives is the day a `--yes` earns its place, and that is that card's line.
    """
    answering(204, {})

    assert main(["note", "delete", "NOTE-12"]) == 0
    assert main(["note", "delete", "NOTE-12", "--yes"]) == 2
    assert "--yes" in capsys.readouterr().err


# ------------------------------------------------------------------------ trash (KAY-139)


def test_trash_lists_trashed_notes_with_when_and_the_cursor(capsys, answering) -> None:
    seen = answering(
        200,
        {
            "notes": [{**GROCERIES, "deleted_at": "2026-12-25T07:00:00+00:00"}],
            "next_cursor": "abc",
        },
    )

    assert main(["note", "trash", "--limit", "1", "--cursor", "prev", "--format", "json"]) == 0
    assert (seen[0].method, seen[0].url.path) == ("GET", "/api/v1/notes/trash")
    assert dict(seen[0].url.params) == {"cursor": "prev", "limit": "1"}
    out = json.loads(capsys.readouterr().out)
    assert out["next_cursor"] == "abc"
    assert out["notes"][0]["deleted_at"] == "2026-12-25T07:00:00+00:00"


def test_restore_posts_and_prints_the_note(capsys, answering) -> None:
    seen = answering(200, GROCERIES)

    assert main(["note", "restore", "NOTE-12"]) == 0
    assert (seen[0].method, seen[0].url.path) == ("POST", "/api/v1/notes/NOTE-12/restore")
    assert "NOTE-12" in capsys.readouterr().out


def test_purge_deletes_the_purge_route_and_says_so(capsys, answering) -> None:
    seen = answering(204, {})

    assert main(["note", "purge", "NOTE-12", "--json"]) == 0
    assert (seen[0].method, seen[0].url.path) == ("DELETE", "/api/v1/notes/NOTE-12/purge")
    assert json.loads(capsys.readouterr().out) == {"ref": "NOTE-12", "purged": True}


def test_purge_of_a_live_note_is_exit_six(capsys, answering) -> None:
    """`409 note_not_in_trash` takes the existing 409 exit, with no new code in `failures.py`."""
    answering(409, {"error": {"code": "note_not_in_trash", "message": "not trashed"}})

    assert main(["note", "purge", "NOTE-12"]) == 6


def test_purge_and_restore_take_no_confirmation_flag(answering) -> None:
    answering(204, {})

    assert main(["note", "purge", "NOTE-12", "--yes"]) == 2


# ------------------------------------------------------------- the ref, on every verb


@pytest.mark.parametrize(
    "argv",
    [
        ["note", "get", "#NOTE-12"],
        ["note", "edit", "#NOTE-12", "--title", "x"],
        ["note", "move", "#NOTE-12", "x.md"],
        ["note", "delete", "#NOTE-12"],
    ],
    ids=["get", "edit", "move", "delete"],
)
def test_a_malformed_ref_reaches_the_api_and_exits_two(capsys, answering, argv) -> None:
    """ADR 0008 makes ``#NOTE-12`` a `400` **by design**, and KAN-718 makes a `400` exit `2`. Both
    halves have to hold on every ref-taking verb: a client that normalised the ``#`` away would turn
    a designed refusal into a silent success, and one that let httpx read it as a URL fragment would
    send a request the caller never made.
    """
    seen = answering(400, MALFORMED_REF)

    assert main(argv) == 2
    assert seen[0].url.raw_path.decode() == "/api/v1/notes/%23NOTE-12"
    assert capsys.readouterr().out.startswith("error\tinvalid_note_ref\t")


@pytest.mark.parametrize(
    "argv",
    [
        ["note", "edit", "note-12", "--title", "x"],
        ["note", "move", "12", "x.md"],
        ["note", "delete", "NOTE-12"],
    ],
    ids=["edit lower", "move bare", "delete canonical"],
)
def test_every_spelling_of_a_ref_is_passed_through_untouched(answering, argv) -> None:
    """One resolver, in the backend (ADR 0008). A second one in an adapter would disagree."""
    seen = answering(204 if argv[1] == "delete" else 200, GROCERIES)
    main(argv)

    assert seen[0].url.path == f"/api/v1/notes/{argv[2]}"


# -------------------------------------------------------------- the flags every verb has


@pytest.mark.parametrize("fmt", ["human", "json", "toon"])
def test_every_write_verb_honours_the_published_formats(capsys, answering, fmt: str) -> None:
    """ADR 0005 §contract 1 is a promise about *every* verb, and the way it breaks is a verb added
    later without the flags. `output_flags()` is a parent parser precisely so it cannot be."""
    answering(201, GROCERIES)
    assert main(["note", "create", "Groceries", "--format", fmt]) == 0
    assert capsys.readouterr().out.strip()


def test_full_restores_the_whole_body_on_a_write(capsys, answering) -> None:
    """Truncation applies to what a write returns, because a write returns a note like any read."""
    long_note = {**GROCERIES, "body": "x" * 900}
    answering(200, long_note)
    main(["note", "edit", "NOTE-12", "--body", "x", "--full"])

    assert "truncated" not in capsys.readouterr().out


def test_a_write_truncates_by_default(capsys, answering) -> None:
    long_note = {**GROCERIES, "body": "x" * 900}
    answering(200, long_note)
    main(["note", "edit", "NOTE-12", "--body", "x"])

    assert "(truncated, 900 chars total" in capsys.readouterr().out


def test_a_write_makes_exactly_one_request(answering) -> None:
    """No read-before-write. A client that fetched the precondition itself would look safer and
    would disable the guarantee — the token would name a version read microseconds ago rather than
    the version the caller's edit was based on."""
    seen = answering(200, GROCERIES)
    main(["note", "edit", "NOTE-12", "--body", "new"])

    # KAN-1816: one WRITE, and it is the first request. The one read that may follow it is the
    # format-hint probe (`GET .../format-check`) — after the save, never a precondition fetch.
    writes = [r for r in seen if r.method != "GET"]
    assert len(writes) == 1
    assert seen[0] is writes[0]
    assert all(r.url.path.endswith("/format-check") for r in seen[1:])
    assert len(seen) <= 2


def test_tree_lists_one_level_of_the_folder_tree(capsys, answering) -> None:
    seen = answering(200, {"notes": [{**GROCERIES, "path": "home/a/b.md"}, GROCERIES]})

    assert main(["note", "tree", "home", "--personal", "--json"]) == 0
    assert (seen[0].method, seen[0].url.path) == ("GET", "/api/v1/notes")
    assert seen[0].url.params["workspace_id"] == "personal"
    rows = json.loads(capsys.readouterr().out)["entries"]
    assert [(r["path"], r["kind"]) for r in rows] == [
        ("home/a", "folder"),
        ("home/groceries.md", "note"),
    ]


# ------------------------------------------------------------ sections (KAY-220)

SECTIONED = {**GROCERIES, "body": "# List\n\n## Dairy\n\nmilk\n\n## Veg\n\nkale\n"}


def sectioned(fake_api):
    def handle(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json=SECTIONED)
        return httpx.Response(200, json={**SECTIONED, **json.loads(request.content)})

    return fake_api(handle)


def test_outline_prints_the_heading_map(capsys, answering) -> None:
    answering(200, SECTIONED)
    assert main(["note", "outline", "NOTE-12", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)["headings"]
    assert [(h["line"], h["level"], h["heading"]) for h in out] == [
        (1, 1, "List"),
        (3, 2, "Dairy"),
        (7, 2, "Veg"),
    ]


def test_get_section_reads_one_section(capsys, answering) -> None:
    answering(200, SECTIONED)
    assert main(["note", "get", "NOTE-12", "--section", "Veg", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["body"] == "## Veg\n\nkale"


def test_get_an_unknown_section_is_a_usage_error(capsys, answering) -> None:
    answering(200, SECTIONED)
    assert main(["note", "get", "NOTE-12", "--section", "Fruit"]) == 2
    assert "no section 'Fruit'" in capsys.readouterr().out


def test_edit_section_replaces_it_and_guards_with_the_read(fake_api) -> None:
    seen = sectioned(fake_api)
    assert main(["note", "edit", "NOTE-12", "--section", "Dairy", "--body", "oat milk"]) == 0
    sent = json.loads(seen[1].content)
    assert sent["body"] == "# List\n\n## Dairy\n\noat milk\n\n## Veg\n\nkale\n"
    assert sent["if_updated_at"] == SECTIONED["updated_at"]


def test_edit_section_without_a_body_or_with_a_title_is_a_usage_error(answering) -> None:
    answering(200, SECTIONED)
    assert main(["note", "edit", "NOTE-12", "--section", "Dairy"]) == 2
    both = ["--section", "Dairy", "--body", "x", "--title", "t"]
    assert main(["note", "edit", "NOTE-12", *both]) == 2


def test_append_adds_to_a_section_or_the_note(fake_api) -> None:
    seen = sectioned(fake_api)
    assert main(["note", "append", "NOTE-12", "--section", "Dairy", "--body", "eggs"]) == 0
    assert "milk\n\neggs\n\n## Veg" in json.loads(seen[1].content)["body"]
    assert main(["note", "append", "NOTE-12", "--body", "end", "--if-updated-at", "T"]) == 0
    sent = json.loads(seen[3].content)
    assert sent["body"].endswith("kale\n\nend\n") and sent["if_updated_at"] == "T"


def test_append_needs_text(answering) -> None:
    answering(200, SECTIONED)
    assert main(["note", "append", "NOTE-12"]) == 2
