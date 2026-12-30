"""``match_lines``: ts_headline's marked fragments to ``{text, marks}`` lines (KAY-205)."""

from app.api.search_context import MAX_LINE_CHARS, MAX_LINES, match_lines

A, Z, GAP = "\x02", "\x03", "\x01"


def test_no_headline_is_no_context() -> None:
    assert match_lines(None) == []
    assert match_lines("") == []


def test_a_match_becomes_offsets_not_markup() -> None:
    assert match_lines(f"deploy the {A}runbook{Z} today") == [
        {"text": "deploy the runbook today", "marks": [[11, 18]]}
    ]


def test_only_lines_with_a_match_are_kept() -> None:
    lines = match_lines(f"intro\nthe {A}plan{Z} is here\noutro")
    assert [line["text"] for line in lines] == ["the plan is here"]


def test_a_notes_own_markup_is_just_text() -> None:
    assert match_lines(f"<b>{A}x{Z}</b>")[0]["text"] == "<b>x</b>"


def test_fragments_are_split_and_capped() -> None:
    headline = GAP.join(f"{A}hit{Z} {n}" for n in range(MAX_LINES + 2))
    assert len(match_lines(headline)) == MAX_LINES


def test_a_long_line_is_clipped_around_the_match() -> None:
    line = match_lines("x" * 500 + f" {A}needle{Z} " + "y" * 500)[0]
    assert len(str(line["text"])) <= MAX_LINE_CHARS
    start, end = line["marks"][0]  # type: ignore[index]
    assert str(line["text"])[start:end] == "needle"


def test_a_match_spanning_a_line_break_marks_both_lines() -> None:
    lines = match_lines(f"a {A}b\nc{Z} d")
    assert [line["text"] for line in lines] == ["a b", "c d"]
