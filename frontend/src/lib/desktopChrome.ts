/**
 * KAY-197: the pure decisions behind the desktop shell's chrome, so they are unit-tested without a
 * browser. The measured layout is NOTE-62 (Obsidian 1.16.2 at 1440x900): a full-height left sidebar,
 * a tab bar and a view header over the note, a right sidebar, and a small floating status bar. That
 * version has no ribbon, so there is none here either.
 *
 * Only the expanded class gets this chrome. Medium keeps the topbar and nav rail; compact has the
 * phone bar and drawer (KAY-209, `lib/drawer.ts`). Tokens is a Settings page, so it gets the same
 * frame as its siblings (KAY-188).
 */

import type { Route } from "./router";
import type { WindowClass } from "./windowClass";

/** Whether the shell is drawn as the desktop layout: expanded, signed in, and not a bare page. */
export function desktopChrome(
  windowClass: WindowClass,
  route: Route,
  authed: boolean,
): boolean {
  return (
    authed && windowClass === "expanded" && route.name !== "device"
  );
}

/** The path as breadcrumb segments, ending in the title: `projects/kaya` + `Plan` is three. */
export function breadcrumb(path: string, title: string): string[] {
  const folders = path.split("/").filter((segment) => segment !== "");
  return [...folders, title];
}

/**
 * Which segments the breadcrumb shows. Past `max` the middle ones collapse into one `…` so the
 * first folder and the last two stay readable; the full path is the title attribute.
 */
export function visibleCrumbs(segments: string[], max = 4): string[] {
  if (segments.length <= max) {
    return segments;
  }
  return [segments[0], "…", ...segments.slice(segments.length - (max - 2))];
}

export function wordCount(text: string): number {
  const words = text.match(/\S+/g);
  return words === null ? 0 : words.length;
}

/** Characters as a person counts them (code points, not UTF-16 units). */
export function characterCount(text: string): number {
  return Array.from(text).length;
}

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** The status bar's text segments, left to right. A backlink count that is unknown is omitted. */
export function statusSegments(
  backlinks: number | null,
  text: string,
): string[] {
  const segments: string[] = [];
  if (backlinks !== null) {
    segments.push(plural(backlinks, "backlink", "backlinks"));
  }
  segments.push(
    `${plural(wordCount(text), "word", "words")} ${plural(characterCount(text), "character", "characters")}`,
  );
  return segments;
}

/** What the pane's single tab says: the note's title, otherwise the section's name. */
export function tabLabel(route: Route, noteTitle: string | null): string {
  switch (route.name) {
    case "note":
      return noteTitle ?? route.ref;
    case "graph":
      return "Graph";
    case "settings":
    case "tokens":
    case "pandan":
      return "Settings";
    case "trash":
      return "Trash";
    case "workspaces":
      return "Workspaces";
    default:
      return "New tab";
  }
}
