"""The matching lines of a search hit (KAY-205), read out of ``ts_headline``'s marked-up fragments.

``app/auth/authorization.py``'s ``search_headline`` brackets each match with control characters;
this turns the result into at most ``MAX_LINES`` lines of ``{text, marks}`` where ``marks`` are
``[start, end)`` offsets into ``text`` (so a client highlights without parsing markup, and a note's
own ``<b>`` is just text). Only lines that contain a match are kept."""

from app.auth.authorization import HIT_GAP, HIT_START, HIT_STOP

MAX_LINES = 3
MAX_LINE_CHARS = 200


def match_lines(headline: str | None) -> list[dict[str, object]]:
    if not headline:
        return []
    lines: list[dict[str, object]] = []
    for fragment in headline.split(HIT_GAP):
        open_ = False
        for raw in fragment.split("\n"):
            text: list[str] = []
            marks: list[list[int]] = []
            start = size = 0
            for char in raw:
                if char == HIT_START:
                    open_, start = True, size
                elif char == HIT_STOP:
                    if open_ and size > start:
                        marks.append([start, size])
                    open_ = False
                else:
                    text.append(char)
                    size += 1
            if open_ and size > start:
                marks.append([start, size])  # a match that runs on to the next line
            line = "".join(text)
            if marks and line.strip():
                lines.append(_clip(line, marks))
            if len(lines) == MAX_LINES:
                return lines
    return lines


def _clip(line: str, marks: list[list[int]]) -> dict[str, object]:
    """Trim to ``MAX_LINE_CHARS`` around the first mark, dropping marks that fall outside."""
    lead = len(line) - len(line.lstrip())
    first = marks[0][0]
    begin = lead
    if len(line) > MAX_LINE_CHARS:
        begin = max(lead, min(first - 40, len(line) - MAX_LINE_CHARS))
    chunk = line[begin : begin + MAX_LINE_CHARS].rstrip()
    shifted = [
        [max(s, begin) - begin, min(e, begin + len(chunk)) - begin]
        for s, e in marks
        if e > begin and s < begin + len(chunk)
    ]
    return {"text": chunk, "marks": shifted}
