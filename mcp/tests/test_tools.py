"""Each of the six tools, called through `MCPServer.call_tool` — argument validation, the
`kaya_mcp.tools` body and `render()`. Nothing here mocks anything below the HTTP boundary: only
the socket is fake (`conftest.fake_api`/`answering`).

**`call_tool` is the SDK's convenience wrapper, not the JSON-RPC dispatch path** — read from the
installed package while writing this suite: `MCPServer._handle_call_tool` is what catches a raised
exception and returns `CallToolResult(is_error=True, ...)`, and `call_tool` is one layer below
that, so a failure here surfaces as a **raised** `ToolError` rather than a returned result. That
is still exactly what `kaya_mcp.server._fail` is supposed to produce — the SDK's own tool-error
type, carrying the JSON-encoded `error_payload` object as its message — so `call_error` below
asserts on that. `test_protocol_e2e.py` is the file that drives a real client/server session over
an in-memory transport and proves the thing SLICES §V6's demo actually describes: that the same
failure reaches an MCP *client* as `CallToolResult(is_error=True)`, not a raised exception a host
would have to catch specially.

One happy path and at least one failure path per tool (KAN-569's brief). `get_backlinks` keeps its
own file, `test_get_backlinks.py` — it had one because its behaviour was distinct (it refused every
call), and it keeps one because KAN-964 inverted those assertions rather than deleting them, and
that account is worth a docstring of its own.
"""

import json

import anyio
import httpx
import pytest
from conftest import BASE_URL, GROCERIES, NOTES, TOKEN
from mcp.server.mcpserver.exceptions import ToolError

from kaya_mcp.server import server


def call(name: str, **arguments):
    return anyio.run(lambda: server.call_tool(name, arguments))


def call_error(name: str, **arguments) -> str:
    """Call a tool expected to fail; return the `ToolError`'s message text."""
    with pytest.raises(ToolError) as excinfo:
        call(name, **arguments)
    return str(excinfo.value)


# --------------------------------------------------------------------------------- list_notes


def test_list_notes_returns_the_shaped_payload(answering) -> None:
    answering(200, NOTES)
    result = call("list_notes")
    assert result.is_error is False
    assert [n["ref"] for n in result.structured_content["notes"]] == ["NOTE-12", "NOTE-3"]
    assert result.structured_content["summary"] == {"count": 2}


def test_list_workspaces_returns_the_callers_workspaces_with_their_role(answering) -> None:
    seen = answering(
        200,
        [{"id": 4, "name": "Platform", "role": "owner", "created_at": "x", "updated_at": "x"}],
    )
    result = call("list_workspaces")
    assert result.is_error is False
    assert result.structured_content["workspaces"][0]["role"] == "owner"
    assert seen[0].url.path == "/api/v1/workspaces"


def test_list_notes_pages_with_limit_and_cursor(answering) -> None:
    seen = answering(200, {**NOTES, "next_cursor": "abc"})
    result = call("list_notes", limit=1, cursor="prev")
    assert dict(seen[0].url.params) == {"cursor": "prev", "limit": "1"}
    assert result.structured_content["next_cursor"] == "abc"


def test_search_notes_pages_with_limit_and_cursor(answering) -> None:
    seen = answering(200, NOTES)
    call("search_notes", q="reading", limit=2, cursor="prev")
    assert dict(seen[0].url.params) == {"q": "reading", "cursor": "prev", "limit": "2"}


def test_list_notes_honours_fields(answering) -> None:
    answering(200, NOTES)
    result = call("list_notes", fields=["ref", "title"])
    notes = result.structured_content["notes"]
    assert all(set(note) == {"ref", "title"} for note in notes)


def test_list_notes_reports_a_missing_credential_as_a_tool_error() -> None:
    """No `fake_api` installed and no token in the environment: `open_client()` raises
    `MissingCredential` before any request is made, and it must still surface as a structured tool
    error rather than an unhandled exception reaching the host."""
    assert "no_credential" in call_error("list_notes")


def test_list_notes_surfaces_an_api_error_as_a_tool_error(answering) -> None:
    answering(401, {"error": {"code": "invalid_token", "message": "bad token"}})
    text = call_error("list_notes")
    assert "invalid_token" in text
    assert "bad token" in text


# ----------------------------------------------------------------------------------- get_note


def test_get_note_returns_one_note(answering) -> None:
    answering(200, GROCERIES)
    result = call("get_note", ref="NOTE-12")
    assert result.is_error is False
    assert result.structured_content["ref"] == "NOTE-12"
    assert "summary" not in result.structured_content


def test_get_note_reports_a_404_as_a_tool_error(answering) -> None:
    answering(404, {"error": {"code": "note_not_found", "message": "no such note"}})
    assert "note_not_found" in call_error("get_note", ref="NOTE-999")


def test_get_note_surfaces_workspace_id_with_no_code_change_here(answering) -> None:
    """ADR 0017: `get_note`'s tool body is one `client.get_note(ref)` call
    (`kaya_mcp.tools`), and `KayaClient._note` passes the API's response through unchanged — so a
    field the backend added reaches this tool's structured output for free. Proves the card's own
    "no new tool needed" claim rather than just asserting it."""
    answering(200, {**GROCERIES, "workspace_id": 501})
    result = call("get_note", ref="NOTE-12")
    assert result.structured_content["workspace_id"] == 501


# -------------------------------------------------------------------------------- create_note


def test_create_note_sends_the_supplied_fields(answering) -> None:
    seen = answering(201, GROCERIES)
    result = call("create_note", title="Groceries", body="milk\neggs")
    assert result.is_error is False
    assert result.structured_content["ref"] == "NOTE-12"
    sent = json.loads(seen[0].content)
    assert sent == {"title": "Groceries", "body": "milk\neggs"}


def test_create_note_reports_a_422_as_a_tool_error(answering) -> None:
    answering(422, {"error": {"code": "validation_error", "message": "title required"}})
    assert "validation_error" in call_error("create_note", title="")


# ---------------------------------------------------------------------------------- edit_note


def test_edit_note_forwards_the_precondition(answering) -> None:
    seen = answering(200, GROCERIES)
    result = call(
        "edit_note", ref="NOTE-12", title="New title", if_updated_at="2026-08-01T00:00:00Z"
    )
    assert result.is_error is False
    sent = json.loads(seen[0].content)
    assert sent == {"title": "New title", "if_updated_at": "2026-08-01T00:00:00Z"}


def test_edit_note_surfaces_a_409_as_a_structured_tool_error_carrying_both_notes(answering) -> None:
    """SLICES §V6's demo, verbatim: `edit_note` on a stale `updated_at` returns the 409 as a
    structured tool error, with both `attempted` and `stored` still reachable."""
    attempted = {**GROCERIES, "body": "new body"}
    stored = {**GROCERIES, "body": "someone else's edit", "updated_at": "2026-08-09T12:00:00Z"}
    answering(
        409,
        {
            "error": {
                "code": "note_conflict",
                "message": "the note has changed",
                "attempted": attempted,
                "stored": stored,
            }
        },
    )
    text = call_error(
        "edit_note", ref="NOTE-12", body="new body", if_updated_at="2026-08-01T00:00:00Z"
    )
    assert "note_conflict" in text
    assert "new body" in text
    assert "someone else's edit" in text


def test_edit_note_with_nothing_to_change_is_a_tool_error(answering) -> None:
    """`KayaClient.update_note` refuses client-side before any request — a `UsageError`, still a
    `KayaError`, still caught the same way. A credential is configured so the refusal proven here
    is the client's own, not `MissingCredential` arriving first."""
    seen = answering(200, GROCERIES)
    assert "usage" in call_error("edit_note", ref="NOTE-12")
    assert seen == []


# ------------------------------------------------------- format (KAN-1816, KAN-1814's contract)


def _formatting_api(changed_lines: int):
    """PATCH/POST answer the note; `format-check` answers the KAN-1814 verdict."""

    def handle(request):
        if request.url.path.endswith("/format-check"):
            return httpx.Response(
                200, json={"changed": changed_lines > 0, "changed_lines": changed_lines}
            )
        return httpx.Response(201 if request.method == "POST" else 200, json=GROCERIES)

    return handle


def test_edit_note_format_alone_is_a_format_only_patch(answering) -> None:
    seen = answering(200, GROCERIES)
    result = call("edit_note", ref="NOTE-12", format=True, if_updated_at="2026-08-01T00:00:00Z")
    assert result.is_error is False
    assert json.loads(seen[0].content) == {"format": True, "if_updated_at": "2026-08-01T00:00:00Z"}
    assert len(seen) == 1  # just formatted: no hint probe


def test_edit_note_without_format_never_sends_the_flag(fake_api) -> None:
    seen = fake_api(_formatting_api(0))
    call("edit_note", ref="NOTE-12", body="x")
    assert "format" not in json.loads(seen[0].content)


def test_an_unformatted_write_carries_the_hint_in_the_structured_result(fake_api) -> None:
    fake_api(_formatting_api(3))
    for result in (
        call("edit_note", ref="NOTE-12", body="*  x"),
        call("create_note", title="t", body="*  x"),
    ):
        assert result.structured_content["help"] == [
            "kaya note format <ref>  # 3 lines would change"
        ]


def test_a_formatted_write_carries_no_hint(fake_api) -> None:
    fake_api(_formatting_api(0))
    for result in (
        call("edit_note", ref="NOTE-12", body="- x"),
        call("create_note", title="t", body="- x"),
    ):
        assert "help" not in result.structured_content


# -------------------------------------------------------------------------------- search_notes


def test_search_notes_forwards_q_as_a_query_parameter(answering) -> None:
    seen = answering(200, NOTES)
    result = call("search_notes", q="reading list")
    assert result.is_error is False
    assert seen[0].url.path == "/api/v1/notes"
    assert dict(seen[0].url.params) == {"q": "reading list"}


def test_search_notes_honours_fields(answering) -> None:
    answering(200, NOTES)
    result = call("search_notes", q="reading", fields=["ref"])
    notes = result.structured_content["notes"]
    assert all(set(note) == {"ref"} for note in notes)


def test_search_notes_reports_a_blank_query_refusal_as_a_tool_error(answering) -> None:
    answering(400, {"error": {"code": "empty_search_query", "message": "q must not be blank"}})
    assert "empty_search_query" in call_error("search_notes", q="   ")


def test_base_url_and_token_reach_the_request(answering) -> None:
    """A sanity check on the fixture itself: the fake API really is being asked, at the address
    and with the bearer the fixture configured — not a stub returning canned data unconditionally.
    """
    seen = answering(200, NOTES)
    call("list_notes")
    assert str(seen[0].url).startswith(BASE_URL)
    assert seen[0].headers["authorization"] == f"Bearer {TOKEN}"


# ------------------------------------------------------------ tree, move, trash (KAY-219)


def test_list_tree_returns_one_folder_level(answering) -> None:
    answering(200, NOTES)
    result = call("list_tree", path="home")
    assert result.is_error is False
    assert [(e["path"], e["kind"]) for e in result.structured_content["entries"]] == [
        ("home/groceries.md", "note")
    ]


def test_list_tree_forwards_the_container(answering) -> None:
    seen = answering(200, {"notes": []})
    call("list_tree", workspace=4)
    assert seen[0].url.params["workspace_id"] == "4"


def test_move_note_patches_only_the_path(answering) -> None:
    seen = answering(200, GROCERIES)
    result = call("move_note", ref="NOTE-12", path="archive/g.md")
    assert result.is_error is False
    assert (seen[0].method, seen[0].url.path) == ("PATCH", "/api/v1/notes/NOTE-12")
    assert json.loads(seen[0].content) == {"path": "archive/g.md"}


def test_delete_note_trashes_and_says_so(answering) -> None:
    seen = answering(204, {})
    result = call("delete_note", ref="NOTE-12")
    assert (seen[0].method, seen[0].url.path) == ("DELETE", "/api/v1/notes/NOTE-12")
    assert result.structured_content["ref"] == "NOTE-12"
    assert result.structured_content["deleted"] is True


def test_restore_note_posts_to_restore(answering) -> None:
    seen = answering(200, GROCERIES)
    result = call("restore_note", ref="NOTE-12")
    assert result.is_error is False
    assert (seen[0].method, seen[0].url.path) == ("POST", "/api/v1/notes/NOTE-12/restore")


def test_a_missing_note_is_a_structured_not_found_on_delete(answering) -> None:
    answering(404, {"error": {"code": "note_not_found", "message": "no such note"}})
    assert "note_not_found" in call_error("delete_note", ref="NOTE-99")


def test_there_is_no_purge_tool_and_deletion_is_annotated_destructive() -> None:
    tools_ = {t.name: t for t in anyio.run(server.list_tools)}
    assert not {name for name in tools_ if "purge" in name}
    assert tools_["delete_note"].annotations.destructive_hint is True
    assert tools_["list_tree"].annotations.read_only_hint is True
    assert tools_["restore_note"].annotations.destructive_hint is False


# ------------------------------------------------------------ outline and sections (KAY-220)

SECTIONED = {**GROCERIES, "body": "# List\n\n## Dairy\n\nmilk\n\n## Veg\n\nkale\n"}


def sectioned(fake_api):
    def handle(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json=SECTIONED)
        return httpx.Response(200, json={**SECTIONED, **json.loads(request.content)})

    return fake_api(handle)


def test_note_outline_returns_the_heading_map(answering) -> None:
    answering(200, SECTIONED)
    result = call("note_outline", ref="NOTE-12")
    assert [h["heading"] for h in result.structured_content["headings"]] == ["List", "Dairy", "Veg"]
    assert result.structured_content["summary"] == {"count": 3}


def test_get_note_section_returns_only_that_section(answering) -> None:
    answering(200, SECTIONED)
    result = call("get_note", ref="NOTE-12", section="Veg")
    assert result.structured_content["body"] == "## Veg\n\nkale"


def test_edit_note_section_replaces_that_section(fake_api) -> None:
    seen = sectioned(fake_api)
    result = call("edit_note", ref="NOTE-12", section="Dairy", body="oat")
    assert result.is_error is False
    sent = json.loads(seen[1].content)
    assert sent["body"] == "# List\n\n## Dairy\n\noat\n\n## Veg\n\nkale\n"
    assert sent["if_updated_at"] == SECTIONED["updated_at"]


def test_edit_note_append_adds_to_a_section_and_honours_the_callers_guard(fake_api) -> None:
    seen = sectioned(fake_api)
    call("edit_note", ref="NOTE-12", append="eggs", section="Dairy", if_updated_at="T")
    sent = json.loads(seen[1].content)
    assert "milk\n\neggs\n\n## Veg" in sent["body"] and sent["if_updated_at"] == "T"


def test_an_unknown_heading_is_an_error_and_writes_nothing(fake_api) -> None:
    seen = sectioned(fake_api)
    message = call_error("edit_note", ref="NOTE-12", section="Fruit", body="x")
    assert "no section 'Fruit'" in message
    assert [r.method for r in seen] == ["GET"]


@pytest.mark.parametrize(
    "arguments",
    [
        {"append": "x", "body": "y"},
        {"section": "Dairy", "body": "y", "title": "t"},
        {"section": "Dairy"},
    ],
)
def test_a_section_edit_refuses_fields_it_would_ignore(fake_api, arguments) -> None:
    seen = sectioned(fake_api)
    call_error("edit_note", ref="NOTE-12", **arguments)
    assert seen == []


# ------------------------------------------------------------ versions (KAY-221)

VERSIONS = {
    "versions": [
        {
            "id": 2,
            "body": "one\ntwo",
            "created_at": "2026-10-02T00:00:00+00:00",
            "actor": {
                "email": "a@example.com",
                "channel": "token",
                "token": {"id": 1, "prefix": "kaya_pat_ab12", "name": "ci-bot", "kind": None},
            },
        },
        {"id": 1, "body": "one", "created_at": "2026-10-01T00:00:00+00:00", "actor": None},
    ]
}


def test_list_versions_is_compact_by_default_and_shows_the_actor(answering) -> None:
    answering(200, VERSIONS)
    rows = call("list_versions", ref="NOTE-12").structured_content["versions"]
    assert [r["version"] for r in rows] == [2, 1]
    assert "ci-bot" in rows[0]["actor"] and rows[1]["actor"] == "before tracking"
    assert all("body" not in r for r in rows)


def test_list_versions_can_ask_for_bodies(answering) -> None:
    answering(200, VERSIONS)
    rows = call("list_versions", ref="NOTE-12", fields=["version", "body"]).structured_content
    assert rows["versions"][1]["body"] == "one"


def test_diff_version_defaults_to_previous_against_latest(answering) -> None:
    answering(200, VERSIONS)
    out = call("diff_version", ref="NOTE-12").structured_content
    assert (out["from"], out["to"], out["added"], out["removed"]) == (1, 2, 1, 0)
    assert "+two" in out["diff"]


def test_diff_of_an_unknown_version_is_a_usage_error(answering) -> None:
    answering(200, VERSIONS)
    assert '"usage"' in call_error("diff_version", ref="NOTE-12", from_version=1, to_version=9)


def test_restore_version_patches_that_body_with_the_callers_guard(fake_api) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json=VERSIONS)
        return httpx.Response(200, json={**GROCERIES, **json.loads(request.content)})

    seen = fake_api(handle)
    result = call("restore_version", ref="NOTE-12", version=1, if_updated_at="T0")
    assert result.is_error is False
    assert json.loads(seen[-1].content) == {"body": "one", "if_updated_at": "T0"}


def test_restore_of_an_unknown_version_writes_nothing(fake_api) -> None:
    seen = fake_api(lambda request: httpx.Response(200, json=VERSIONS))
    assert "no version 5" in call_error("restore_version", ref="NOTE-12", version=5)
    assert [r.method for r in seen] == ["GET"]


def test_restore_version_is_not_destructive_and_the_reads_are_read_only() -> None:
    by_name = {t.name: t for t in anyio.run(server.list_tools)}
    assert by_name["restore_version"].annotations.destructive_hint is False
    assert by_name["list_versions"].annotations.read_only_hint is True
    assert by_name["diff_version"].annotations.read_only_hint is True
