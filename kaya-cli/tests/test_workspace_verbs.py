"""KAY-175 (ADR 0017): the workspace and member verbs. Wiring only: argv reaches the right client
call, and what comes back is what ``render`` printed. Shaping is pinned in `kaya-client`."""

import json

import httpx
import pytest

from kaya_cli.__main__ import main

WS = {
    "id": 4,
    "name": "Team",
    "role": "owner",
    "created_at": "2026-12-01T00:00:00+00:00",
    "updated_at": "2026-12-01T00:00:00+00:00",
}
USER = "6f1c2c1e-0000-4000-8000-000000000001"
MEMBER = {"user_id": USER, "email": "a@b.co", "role": "editor", "created_at": WS["created_at"]}


def wire(requests) -> list[tuple[str, str]]:
    return [(r.method, r.url.path) for r in requests]


def test_workspaces_lists_with_the_callers_role(capsys, answering) -> None:
    # The API answers a bare array here, which `answering`'s dict-typed signature does not mind.
    seen = answering(200, [WS])
    assert main(["workspaces"]) == 0
    assert wire(seen) == [("GET", "/api/v1/workspaces")]
    out = capsys.readouterr().out
    assert "Team" in out and "owner" in out and "1 workspace" in out


def test_workspace_get_json(capsys, answering) -> None:
    seen = answering(200, WS)
    assert main(["workspace-get", "4", "--json"]) == 0
    assert wire(seen) == [("GET", "/api/v1/workspaces/4")]
    assert json.loads(capsys.readouterr().out) == WS


def test_workspace_create_and_delete(capsys, answering) -> None:
    seen = answering(201, WS)
    assert main(["workspace-create", "Team"]) == 0
    assert json.loads(seen[-1].content) == {"name": "Team"}

    seen = answering(204, {})
    assert main(["workspace-delete", "4", "--json"]) == 0
    assert wire(seen[-1:]) == [("DELETE", "/api/v1/workspaces/4")]
    assert capsys.readouterr().out.endswith('{"id":4,"deleted":true}\n')


def test_a_workspace_id_must_be_a_number(capsys) -> None:
    assert main(["workspace-get", "team"]) == 2
    assert capsys.readouterr().out.startswith("error\tusage\t")


def test_members_member_add_role_remove(answering) -> None:
    seen = answering(200, [MEMBER])
    assert main(["members", "4"]) == 0
    assert wire(seen[-1:]) == [("GET", "/api/v1/workspaces/4/members")]

    seen = answering(201, MEMBER)
    assert main(["member-add", "4", "editor", "--email", "a@b.co"]) == 0
    assert json.loads(seen[-1].content) == {"email": "a@b.co", "role": "editor"}

    seen = answering(200, MEMBER)
    assert main(["member-role", "4", USER, "viewer"]) == 0
    assert wire(seen[-1:]) == [("PATCH", f"/api/v1/workspaces/4/members/{USER}")]

    seen = answering(204, {})
    assert main(["member-remove", "4", USER]) == 0
    assert wire(seen[-1:]) == [("DELETE", f"/api/v1/workspaces/4/members/{USER}")]


@pytest.mark.parametrize(
    "argv",
    [
        ["member-add", "4", "editor"],
        ["member-add", "4", "editor", "--email", "a@b.co", "--user-id", USER],
        ["member-add", "4", "admin", "--email", "a@b.co"],
        ["member-role", "4", USER, "root"],
    ],
)
def test_bad_member_arguments_are_usage_errors_and_send_nothing(argv, capsys, answering) -> None:
    seen = answering(200, MEMBER)
    assert main(argv) == 2
    assert capsys.readouterr().out.startswith("error\tusage\t")
    assert seen == []


def test_last_owner_is_the_conflict_exit(capsys, answering) -> None:
    answering(409, {"error": {"code": "last_owner", "message": "keep one owner"}})
    assert main(["member-role", "4", USER, "viewer"]) == 6


def test_a_non_member_workspace_is_a_404_exit(answering) -> None:
    answering(404, {"error": {"code": "workspace_not_found", "message": "workspace not found"}})
    assert main(["workspace-get", "99"]) == 5


def test_note_create_workspace_still_sends_workspace_id(answering) -> None:
    seen = answering(201, {"ref": "NOTE-1", "id": 1, "title": "t", "body": "", "path": ""})
    main(["note", "create", "t", "--workspace", "4"])
    assert json.loads(seen[-1].content)["workspace_id"] == 4


def test_whoami_reads_me(capsys, answering) -> None:
    seen = answering(200, {"user_id": USER, "email": "a@b.co"})
    assert main(["whoami"]) == 0
    assert wire(seen) == [("GET", "/api/v1/me")]
    assert "a@b.co" in capsys.readouterr().out


def test_member_leave_is_whoami_then_remove_member(fake_api) -> None:
    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"user_id": USER, "email": "a@b.co"})
        return httpx.Response(204)

    seen = fake_api(handler)
    assert main(["member-leave", "4"]) == 0
    assert wire(seen) == [("GET", "/api/v1/me"), ("DELETE", f"/api/v1/workspaces/4/members/{USER}")]


def test_member_leave_as_the_last_owner_is_a_409_exit(fake_api) -> None:
    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"user_id": USER, "email": "a@b.co"})
        return httpx.Response(409, json={"error": {"code": "last_owner", "message": "no"}})

    fake_api(handler)
    assert main(["member-leave", "4"]) == 6
