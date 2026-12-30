/**
 * KAY-205: the pure parts of the Search panel, so they are unit-tested without a browser.
 *
 * Operators are *parsed by the server* (`backend/app/search_query.py`); the SPA only sends the raw
 * string, so a hint here is a typing aid and not a second grammar.
 */

/** A line of a search hit: `marks` are `[start, end)` offsets into `text`. */
export interface MatchLine {
  text: string;
  marks: [number, number][];
}

export interface Segment {
  text: string;
  hit: boolean;
}

/** The line cut at its marks. Out-of-range or overlapping marks are skipped, never thrown on. */
export function highlightSegments(line: MatchLine): Segment[] {
  const segments: Segment[] = [];
  let at = 0;
  const ordered = [...line.marks].sort((a, b) => a[0] - b[0]);
  for (const [start, end] of ordered) {
    if (start < at || end <= start || end > line.text.length) {
      continue;
    }
    if (start > at) {
      segments.push({ text: line.text.slice(at, start), hit: false });
    }
    segments.push({ text: line.text.slice(start, end), hit: true });
    at = end;
  }
  if (at < line.text.length || segments.length === 0) {
    segments.push({ text: line.text.slice(at), hit: false });
  }
  return segments;
}

/** Up/Down over `count` results, clamped at both ends; `-1` is "nothing selected". */
export function moveSelection(
  current: number,
  count: number,
  key: "ArrowDown" | "ArrowUp",
): number {
  if (count === 0) {
    return -1;
  }
  const next = key === "ArrowDown" ? current + 1 : current - 1;
  return Math.min(count - 1, Math.max(0, next));
}

/** Ctrl/Cmd+Shift+F, which the browser leaves to the page. */
export function isSearchShortcut(event: KeyboardEvent): boolean {
  return (
    (event.ctrlKey || event.metaKey) &&
    event.shiftKey &&
    !event.altKey &&
    event.key.toLowerCase() === "f"
  );
}

export interface OperatorHint {
  /** What is typed into the box when the hint is clicked. */
  insert: string;
  label: string;
  title: string;
}

export const OPERATOR_HINTS: readonly OperatorHint[] = [
  { insert: "path:", label: "path:", title: "Path contains: path:projects/kaya" },
  { insert: "title:", label: "title:", title: "Title contains: title:plan" },
  { insert: '""', label: '"phrase"', title: 'Exact phrase: "reading list"' },
  { insert: "-", label: "-word", title: "Leave out a word: -archived (also -path:x)" },
];

export function appendOperator(draft: string, insert: string): string {
  const trimmed = draft.trimEnd();
  return trimmed === "" ? insert : `${trimmed} ${insert}`;
}

export function resultSummary(count: number): string {
  if (count === 0) {
    return "No results";
  }
  return `${count} ${count === 1 ? "result" : "results"}`;
}
