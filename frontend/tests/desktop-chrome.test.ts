import { describe, expect, it } from "vitest";

import {
  breadcrumb,
  characterCount,
  desktopChrome,
  statusSegments,
  tabLabel,
  visibleCrumbs,
  wordCount,
} from "../src/lib/desktopChrome";
import {
  readStoredPanels,
  writeStoredPanels,
} from "../src/lib/shell";

const note = { name: "note", ref: "NOTE-1" } as const;

describe("desktopChrome", () => {
  it("is the expanded, signed-in layout only", () => {
    expect(desktopChrome("expanded", note, true)).toBe(true);
    expect(desktopChrome("expanded", { name: "graph" }, true)).toBe(true);
    expect(desktopChrome("medium", note, true)).toBe(false);
    expect(desktopChrome("compact", note, true)).toBe(false);
    expect(desktopChrome("expanded", note, false)).toBe(false);
  });

  it("leaves the device page alone, and gives Tokens the Settings frame (KAY-188)", () => {
    expect(desktopChrome("expanded", { name: "tokens" }, true)).toBe(true);
    expect(desktopChrome("expanded", { name: "device" }, true)).toBe(false);
  });
});

describe("breadcrumb", () => {
  it("is the folders then the title", () => {
    expect(breadcrumb("projects/kaya/decisions", "ADR 18")).toEqual([
      "projects",
      "kaya",
      "decisions",
      "ADR 18",
    ]);
  });

  it("is the title alone for a note with no folder, and ignores stray slashes", () => {
    expect(breadcrumb("", "Plan")).toEqual(["Plan"]);
    expect(breadcrumb("/a//b/", "T")).toEqual(["a", "b", "T"]);
  });

  it("collapses the middle of a long path to one ellipsis", () => {
    expect(visibleCrumbs(["a", "b", "c", "T"])).toEqual(["a", "b", "c", "T"]);
    expect(visibleCrumbs(["a", "b", "c", "d", "e", "T"])).toEqual([
      "a",
      "…",
      "e",
      "T",
    ]);
  });
});

describe("status text", () => {
  it("counts words and code points", () => {
    expect(wordCount("")).toBe(0);
    expect(wordCount("  one two\nthree  ")).toBe(3);
    expect(characterCount("ab")).toBe(2);
    expect(characterCount("a😀")).toBe(2);
  });

  it("pluralises and omits an unknown backlink count", () => {
    expect(statusSegments(1, "one")).toEqual(["1 backlink", "1 word 3 characters"]);
    expect(statusSegments(0, "a b")).toEqual([
      "0 backlinks",
      "2 words 3 characters",
    ]);
    expect(statusSegments(null, "")).toEqual(["0 words 0 characters"]);
  });
});

describe("tabLabel", () => {
  it("names the note, falling back to its ref, or the section", () => {
    expect(tabLabel(note, "Plan")).toBe("Plan");
    expect(tabLabel(note, null)).toBe("NOTE-1");
    expect(tabLabel({ name: "graph" }, null)).toBe("Graph");
    expect(tabLabel({ name: "pandan" }, null)).toBe("Settings");
    expect(tabLabel({ name: "home" }, null)).toBe("New tab");
  });
});

describe("the sidebar's collapsed state is remembered", () => {
  function memory(): Storage {
    const data = new Map<string, string>();
    return {
      getItem: (k: string) => data.get(k) ?? null,
      setItem: (k: string, v: string) => void data.set(k, v),
    } as unknown as Storage;
  }

  it("round-trips leftOpen for expanded", () => {
    const storage = memory();
    expect(readStoredPanels("expanded", storage).leftOpen).toBe(true);
    writeStoredPanels(
      "expanded",
      { ...readStoredPanels("expanded", storage), leftOpen: false },
      storage,
    );
    expect(readStoredPanels("expanded", storage).leftOpen).toBe(false);
    expect(readStoredPanels("medium", storage).leftOpen).toBe(true);
  });
});
