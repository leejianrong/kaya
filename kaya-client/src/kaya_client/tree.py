"""The folder tree as one level of rows (KAY-219, ADR 0019 `list_tree`).

A folder is only a view of ``note.path`` (ADR 0008): it exists while some note has it as a prefix.
This is the pure grouping, shared by the CLI verb and the MCP tool through
``KayaClient.note_tree``.
"""

from collections.abc import Iterable, Mapping
from typing import Any

FOLDER = "folder"
NOTE = "note"


def clean(path: str | None) -> str:
    """A folder path without surrounding slashes; ``""`` is the root."""
    return (path or "").strip("/")


def one_level(
    notes: Iterable[Mapping[str, Any]], folder: str | None = None
) -> list[dict[str, Any]]:
    """What is directly inside ``folder``: its subfolders (with the count of notes under each,
    however deep), then the notes filed in it. Folders sort by name, notes by path then ref.

    The last path segment is the filename, as in the SPA's tree, so ``a/b/c.md`` is a note in
    folder ``a/b``. A note with no path is a note at the root.
    """
    here = clean(folder)
    prefix = f"{here}/" if here else ""
    counts: dict[str, int] = {}
    leaves: list[dict[str, Any]] = []
    for note in notes:
        path = clean(note.get("path"))
        if prefix and not path.startswith(prefix):
            continue
        rest = path[len(prefix) :]
        head, slash, _ = rest.partition("/")
        if slash:
            counts[prefix + head] = counts.get(prefix + head, 0) + 1
        else:
            leaves.append(
                {
                    "path": path,
                    "kind": NOTE,
                    "ref": note.get("ref"),
                    "title": note.get("title"),
                    "notes": None,
                }
            )
    folders = [
        {"path": name, "kind": FOLDER, "ref": None, "title": None, "notes": count}
        for name, count in sorted(counts.items())
    ]
    leaves.sort(key=lambda row: (row["path"], str(row["ref"])))
    return [*folders, *leaves]
