"""What a search string means (KAY-205): the one parser, read by ``app/auth/authorization.py``.

Search is shaped server-side (it is a ``WHERE`` over ``note.search_vector``), so the operators are
read here and nowhere else: ``kaya note list --q``, the ``search_notes`` MCP tool and the SPA all
send the raw string and get the same grammar (ADR 0004: the adapters forward ``q`` verbatim).

Two operators are filters, and the rest is Postgres' ``websearch_to_tsquery`` grammar, untouched:

- ``path:foo`` keeps notes whose path contains ``foo`` (case-insensitive); ``path:"a b"`` for
  spaces.
- ``title:foo`` is the same over the title.
- ``-path:foo`` / ``-title:foo`` negate a filter.
- ``"exact phrase"``, ``-word`` and bare words stay in ``text`` and are ``websearch_to_tsquery``'s.

There is no ``tag:`` operator because a note has no tag column to query; ``tag:x`` and ``#x`` are
therefore ordinary text. So is any other ``word:`` (an unknown operator is searched literally, never
refused), and an operator with no value (``path:``).
"""

import re
from dataclasses import dataclass

_TOKEN = re.compile(
    r"""
    (?P<filter>(?P<neg>-)?(?P<field>path|title):(?:"(?P<quoted>[^"]+)"|(?P<bare>[^\s"]+)))
    |(?P<phrase>-?"[^"]*"?)
    |(?P<word>\S+)
    """,
    re.IGNORECASE | re.VERBOSE,
)


@dataclass(frozen=True)
class Filter:
    field: str
    value: str
    negated: bool


@dataclass(frozen=True)
class SearchQuery:
    text: str
    """What is left for ``websearch_to_tsquery``: empty when the query is only filters."""
    filters: tuple[Filter, ...]


def parse_search(term: str) -> SearchQuery:
    text: list[str] = []
    filters: list[Filter] = []
    for token in _TOKEN.finditer(term):
        if token["filter"]:
            filters.append(
                Filter(
                    token["field"].lower(),
                    token["quoted"] or token["bare"],
                    token["neg"] is not None,
                )
            )
        else:
            text.append(token[0])
    return SearchQuery(" ".join(text), tuple(filters))
