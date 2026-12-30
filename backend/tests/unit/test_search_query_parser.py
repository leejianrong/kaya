"""``app/search_query.py``: the one place a search string's operators are read (KAY-205).

Pure, no database. ``path:`` and ``title:`` are filters; everything else (words, ``"phrases"``,
``-exclusions`` and any ``unknown:operator``) is handed to ``websearch_to_tsquery`` untouched, so an
operator the parser does not know is searched literally rather than refused."""

import pytest

from app.search_query import parse_search


def test_plain_words_pass_through_unchanged() -> None:
    parsed = parse_search("reading list")
    assert parsed.text == "reading list"
    assert parsed.filters == ()


def test_path_and_title_are_filters_and_leave_the_text() -> None:
    parsed = parse_search("path:projects/kaya title:plan deploy")
    assert parsed.text == "deploy"
    assert [(f.field, f.value, f.negated) for f in parsed.filters] == [
        ("path", "projects/kaya", False),
        ("title", "plan", False),
    ]


def test_a_quoted_operator_value_may_hold_spaces() -> None:
    parsed = parse_search('path:"meeting notes" standup')
    assert parsed.text == "standup"
    assert parsed.filters[0].value == "meeting notes"


def test_a_minus_negates_an_operator() -> None:
    parsed = parse_search("-path:archive roadmap")
    assert parsed.text == "roadmap"
    assert parsed.filters[0].negated is True


def test_operators_are_case_insensitive() -> None:
    assert parse_search("PATH:a").filters[0].field == "path"


@pytest.mark.parametrize(
    "term",
    [
        '"exact phrase"',
        "alpha -beta",
        '-"not this phrase"',
        "tag:work",  # unknown operator: searched literally
        "#idea",
        "path:",  # an operator with no value is not an operator
        "url http://x.y/z",
        '"unbalanced quote',
    ],
)
def test_everything_else_is_forwarded_verbatim(term: str) -> None:
    parsed = parse_search(term)
    assert parsed.text == term
    assert parsed.filters == ()


def test_an_operator_inside_a_phrase_is_part_of_the_phrase() -> None:
    parsed = parse_search('"see path:x here"')
    assert parsed.text == '"see path:x here"'
    assert parsed.filters == ()


def test_operators_only_leaves_empty_text() -> None:
    parsed = parse_search("path:a")
    assert parsed.text == ""
    assert len(parsed.filters) == 1
