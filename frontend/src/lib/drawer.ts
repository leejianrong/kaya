/**
 * KAY-209: the pure parts of the phone's left drawer (NOTE-62, "Phone": a ~328px drawer over a
 * dimmed note, a panel switcher at its foot). Unit-tested without a browser; `App.svelte` owns the
 * open state and `components/DrawerFooter.svelte` draws the switcher.
 */

import type { Route } from "./router";

/** The drawer's width in CSS px; CSS caps it at 86% of a narrower window. */
export const DRAWER_WIDTH_PX = 328;

/** A leftward swipe of the drawer at least this far (CSS px) closes it. */
export const DRAWER_SWIPE_PX = 64;

/**
 * Whether a pointer drag of (`dx`, `dy`) closes the drawer: mostly horizontal, to the left. A
 * vertical drag is the list scrolling, which must never close it.
 */
export function swipeClosesDrawer(dx: number, dy: number): boolean {
  return -dx >= DRAWER_SWIPE_PX && Math.abs(dx) > Math.abs(dy) * 1.5;
}

/**
 * Whether the drawer is open when a route arrives. Home has no note to show, so the person lands on
 * the explorer; every other route closes it (a tapped note or section leaves the drawer behind).
 */
export function drawerOpenOnRoute(route: Route): boolean {
  return route.name === "home";
}

export type DrawerPanel = "files" | "search";

export interface DrawerSwitch {
  id: "files" | "search" | "graph";
  label: string;
  icon: "notes" | "search" | "graph";
}

/** The switcher's destinations, in order. Files and Search are panels; Graph is a route. */
export const DRAWER_SWITCH: readonly DrawerSwitch[] = [
  { id: "files", label: "Files", icon: "notes" },
  { id: "search", label: "Search", icon: "search" },
  { id: "graph", label: "Graph", icon: "graph" },
];
