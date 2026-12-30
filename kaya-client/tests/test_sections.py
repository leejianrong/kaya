"""KAY-220: the heading map and the section edits, as pure text."""

import pytest

from kaya_client import UsageError, sections

BODY = """# Plan

intro

## Goals

- one

### Detail

deep

## Risks

none

```
# not a heading
```
"""


def test_outline_lists_headings_with_lines_and_skips_fenced_code() -> None:
    assert [(h.line, h.level, h.text) for h in sections.outline(BODY)] == [
        (1, 1, "Plan"),
        (5, 2, "Goals"),
        (9, 3, "Detail"),
        (13, 2, "Risks"),
    ]


def test_a_section_includes_its_subsections_and_stops_at_a_sibling() -> None:
    assert sections.read_section("N", BODY, "Goals") == "## Goals\n\n- one\n\n### Detail\n\ndeep"
    assert sections.read_section("N", BODY, "## goals").startswith("## Goals")


def test_replace_keeps_the_heading_and_the_neighbours() -> None:
    out = sections.replace_section("N", BODY, "Goals", "- two\n")
    assert "## Goals\n\n- two\n\n## Risks" in out
    assert out.startswith("# Plan\n\nintro\n\n") and out.endswith("```\n")
    assert "Detail" not in out


def test_replace_the_last_section_adds_no_trailing_blank_line() -> None:
    assert sections.replace_section("N", "# A\n\nx\n## B\ny", "B", "z") == "# A\n\nx\n## B\n\nz"


def test_append_to_a_section_lands_before_the_next_heading() -> None:
    out = sections.append_to_section("N", BODY, "Goals", "- three")
    assert "deep\n\n- three\n\n## Risks" in out


def test_append_to_the_note_goes_at_the_end() -> None:
    assert sections.append_to_section("N", "# A\n\nx\n", None, "more") == "# A\n\nx\n\nmore\n"
    assert sections.append_to_section("N", "", None, "more") == "more\n"


def test_an_unknown_heading_is_a_usage_error_listing_the_real_ones() -> None:
    with pytest.raises(UsageError) as error:
        sections.read_section("NOTE-1", BODY, "Nope")
    assert "no section 'Nope'" in str(error.value) and "'Goals'" in str(error.value)
    assert error.value.arg == "section"


def test_a_repeated_heading_needs_an_index() -> None:
    body = "# A\n\none\n\n# A\n\ntwo\n"
    with pytest.raises(UsageError, match="2 sections"):
        sections.read_section("N", body, "A")
    assert sections.read_section("N", body, "A#2") == "# A\n\ntwo"
