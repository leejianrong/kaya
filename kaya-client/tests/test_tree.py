"""KAY-219: `note_tree` groups the note list into one folder level, client-side (ADR 0008)."""

import httpx
from test_writes import client_over

from kaya_client import tree


def note(ref: str, path: str, title: str = "T") -> dict:
    return {"ref": ref, "title": title, "path": path}


NOTES = [
    note("NOTE-1", "projects/x/plan.md"),
    note("NOTE-2", "projects/x/deep/log.md"),
    note("NOTE-3", "projects/readme.md"),
    note("NOTE-4", "inbox.md"),
    note("NOTE-5", ""),
    note("NOTE-6", "journal/2026/a.md"),
]


def rows(folder=None):
    return [(r["path"], r["kind"], r["ref"], r["notes"]) for r in tree.one_level(NOTES, folder)]


def test_the_root_lists_folders_with_deep_counts_then_unfiled_notes() -> None:
    assert rows() == [
        ("journal", "folder", None, 1),
        ("projects", "folder", None, 3),
        ("", "note", "NOTE-5", None),
        ("inbox.md", "note", "NOTE-4", None),
    ]


def test_a_folder_lists_its_subfolders_and_its_own_notes() -> None:
    assert rows("projects") == [
        ("projects/x", "folder", None, 2),
        ("projects/readme.md", "note", "NOTE-3", None),
    ]
    assert rows("/projects/x/") == [
        ("projects/x/deep", "folder", None, 1),
        ("projects/x/plan.md", "note", "NOTE-1", None),
    ]


def test_a_folder_name_is_not_a_prefix_match() -> None:
    assert rows("proj") == []


def test_note_tree_pages_through_every_note_and_forwards_the_container() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"notes": NOTES[:2]})

    payload = client_over(handle).note_tree("projects", workspace_id=4)
    assert seen[0].url.params["workspace_id"] == "4"
    assert seen[0].url.params["limit"] == "200"
    assert payload.noun == "entry" and payload.columns == ("path", "kind", "ref", "notes")
    assert [r["path"] for r in payload.records] == ["projects/x"]
