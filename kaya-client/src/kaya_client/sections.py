"""Markdown sections: a heading map, and reading, replacing or appending to one (KAY-220, ADR 0019).

Pure text functions over a note body, shared by `note outline`, `note get --section`, `note edit
--section` and `note append`, and by the MCP tools that mirror them. A section runs from its
heading line to the next heading of the same or a higher level, so its subsections belong to it.
ATX headings only (`# Title`); a `#` line inside a fenced code block is not a heading.
"""

import re
from dataclasses import dataclass

from kaya_client.errors import UsageError

_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_INDEXED = re.compile(r"^(.*)#(\d+)$")
SECTION_ARG = "section"


@dataclass(frozen=True)
class Heading:
    line: int  # 1-based, as an editor shows it
    level: int
    text: str


def outline(body: str) -> list[Heading]:
    """Every heading in ``body``, in order."""
    found: list[Heading] = []
    fence: str | None = None
    for number, line in enumerate(body.split("\n"), start=1):
        opened = _FENCE.match(line)
        if opened:
            marker = opened.group(1)[0]
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
            continue
        if fence is not None:
            continue
        match = _HEADING.match(line)
        if match:
            found.append(Heading(number, len(match.group(1)), match.group(2).strip()))
    return found


def _span(lines: list[str], headings: list[Heading], index: int) -> tuple[int, int]:
    """``(start, end)`` line indexes (0-based, end exclusive) of ``headings[index]``'s section."""
    me = headings[index]
    end = len(lines)
    for later in headings[index + 1 :]:
        if later.level <= me.level:
            end = later.line - 1
            break
    return me.line - 1, end


def _find(ref: str, body: str, section: str) -> tuple[list[str], tuple[int, int]]:
    wanted = section.strip().lstrip("#").strip()
    headings = outline(body)
    texts = [h.text for h in headings]

    def hits(name: str) -> list[int]:
        exact = [i for i, text in enumerate(texts) if text == name]
        return exact or [i for i, text in enumerate(texts) if text.casefold() == name.casefold()]

    matches = hits(wanted)
    if not matches:
        indexed = _INDEXED.match(wanted)
        if indexed:
            candidates = hits(indexed.group(1).strip())
            nth = int(indexed.group(2))
            if 1 <= nth <= len(candidates):
                matches = [candidates[nth - 1]]
    if not matches:
        listing = ", ".join(repr(t) for t in texts[:20]) or "none"
        raise UsageError(
            f"{ref} has no section {section!r}; its headings are: {listing}", arg=SECTION_ARG
        )
    if len(matches) > 1:
        raise UsageError(
            f"{ref} has {len(matches)} sections called {section!r}; "
            f"name one as '{wanted}#1' to '{wanted}#{len(matches)}'",
            arg=SECTION_ARG,
        )
    lines = body.split("\n")
    return lines, _span(lines, headings, matches[0])


def read_section(ref: str, body: str, section: str) -> str:
    """The heading line and what is under it, to the next heading of the same or higher level."""
    lines, (start, end) = _find(ref, body, section)
    return "\n".join(lines[start:end]).rstrip()


def replace_section(ref: str, body: str, section: str, text: str) -> str:
    """``body`` with the section's content swapped for ``text``; the heading line stays."""
    lines, (start, end) = _find(ref, body, section)
    new = text.strip("\n")
    middle = ["", *new.split("\n")] if new else []
    tail = lines[end:]
    if tail:
        middle.append("")
    return "\n".join([*lines[: start + 1], *middle, *tail])


def append_to_section(ref: str, body: str, section: str | None, text: str) -> str:
    """``body`` with ``text`` added at the end of the section, or at the end of the note."""
    new = text.strip("\n")
    if section is None:
        return f"{body.rstrip(chr(10))}\n\n{new}\n" if body.strip() else f"{new}\n"
    lines, (start, end) = _find(ref, body, section)
    stop = end
    while stop > start + 1 and not lines[stop - 1].strip():
        stop -= 1
    tail = lines[end:]
    added = ["", *new.split("\n")]
    if tail:
        added.append("")
    return "\n".join([*lines[:stop], *added, *tail])
