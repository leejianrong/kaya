import { describe, expect, it } from "vitest";

import {
  OPERATOR_HINTS,
  appendOperator,
  highlightSegments,
  isSearchShortcut,
  moveSelection,
  resultSummary,
} from "../src/lib/search";

describe("highlightSegments", () => {
  it("splits a line at its marks, in order", () => {
    expect(
      highlightSegments({ text: "restart the runbook now", marks: [[12, 19]] }),
    ).toEqual([
      { text: "restart the ", hit: false },
      { text: "runbook", hit: true },
      { text: " now", hit: false },
    ]);
  });

  it("handles a mark at either end and several marks", () => {
    expect(
      highlightSegments({ text: "ab cd ab", marks: [[0, 2], [6, 8]] }),
    ).toEqual([
      { text: "ab", hit: true },
      { text: " cd ", hit: false },
      { text: "ab", hit: true },
    ]);
  });

  it("is the whole line, unmarked, when there are no marks", () => {
    expect(highlightSegments({ text: "plain", marks: [] })).toEqual([
      { text: "plain", hit: false },
    ]);
  });

  it("ignores out-of-range and overlapping marks rather than throwing", () => {
    expect(
      highlightSegments({ text: "abcdef", marks: [[2, 4], [3, 5], [9, 12]] }),
    ).toEqual([
      { text: "ab", hit: false },
      { text: "cd", hit: true },
      { text: "ef", hit: false },
    ]);
  });

  it("never turns markup in the text into anything but text", () => {
    const [segment] = highlightSegments({ text: "<b>x</b>", marks: [] });
    expect(segment.text).toBe("<b>x</b>");
  });
});

describe("moveSelection", () => {
  it("moves down and up and stops at the ends", () => {
    expect(moveSelection(0, 3, "ArrowDown")).toBe(1);
    expect(moveSelection(2, 3, "ArrowDown")).toBe(2);
    expect(moveSelection(1, 3, "ArrowUp")).toBe(0);
    expect(moveSelection(0, 3, "ArrowUp")).toBe(0);
  });

  it("starts at the first result from no selection", () => {
    expect(moveSelection(-1, 3, "ArrowDown")).toBe(0);
  });

  it("is -1 when there is nothing to select", () => {
    expect(moveSelection(0, 0, "ArrowDown")).toBe(-1);
  });
});

describe("isSearchShortcut", () => {
  const key = (init: Partial<KeyboardEvent>) =>
    ({ key: "F", ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, ...init }) as KeyboardEvent;

  it("is Ctrl or Cmd with Shift and F", () => {
    expect(isSearchShortcut(key({ ctrlKey: true, shiftKey: true }))).toBe(true);
    expect(isSearchShortcut(key({ metaKey: true, shiftKey: true, key: "f" }))).toBe(true);
  });

  it("is not Ctrl+F, not Shift+F, not with Alt", () => {
    expect(isSearchShortcut(key({ ctrlKey: true, key: "f" }))).toBe(false);
    expect(isSearchShortcut(key({ shiftKey: true }))).toBe(false);
    expect(isSearchShortcut(key({ ctrlKey: true, shiftKey: true, altKey: true }))).toBe(false);
  });
});

describe("appendOperator", () => {
  it("adds the operator after what is typed, separated by one space", () => {
    expect(appendOperator("deploy", "path:")).toBe("deploy path:");
    expect(appendOperator("deploy ", "path:")).toBe("deploy path:");
    expect(appendOperator("", "title:")).toBe("title:");
  });

  it("names the four operators the backend reads", () => {
    expect(OPERATOR_HINTS.map((hint) => hint.insert)).toEqual([
      "path:",
      "title:",
      '""',
      "-",
    ]);
  });
});

describe("resultSummary", () => {
  it("counts notes, with the singular", () => {
    expect(resultSummary(0)).toBe("No results");
    expect(resultSummary(1)).toBe("1 result");
    expect(resultSummary(12)).toBe("12 results");
  });
});
