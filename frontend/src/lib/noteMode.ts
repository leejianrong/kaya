/**
 * The Read | Edit | Split switch's decisions (KAN-1819) — pure, so each one is unit-tested without a
 * browser. `App.svelte` owns the state; `components/ModeSwitch.svelte` is the control. Nothing here
 * imports a component, and nothing here touches the editor: the mode changes the layout *around*
 * `EditorPane`, never its mount.
 *
 * - **read**: the rendered note alone.
 * - **edit**: the editor alone.
 * - **split**: editor and preview side by side. Only at `expanded` — two columns below 840px are two
 *   cramped columns — and only while the note column is at least {@link SPLIT_MIN_NOTE_PX} wide
 *   (KAY-179: at 1024px a 272px list and a 300px pane left the editor 140px). The segment is
 *   *hidden* otherwise, not disabled (the convention the sidebar's tree toggle already uses while a
 *   search is on). A remembered Split is not rewritten when it is hidden, so it returns at width.
 */

import type { WindowClass } from './windowClass'

export type NoteMode = 'read' | 'edit' | 'split'

/** In switch order. */
export const MODES: readonly NoteMode[] = ['read', 'edit', 'split']

/** Below this a split gives the editor about half of it: too little to type in (KAY-179). */
export const SPLIT_MIN_NOTE_PX = 480

/** What is left for the note once the list and a beside-pane have taken their widths. */
export function noteColumnWidth(viewport: number, left: number, right: number): number {
  return viewport - left - right
}

/** `noteWidth` is the note column's width in CSS px; omitted, only the window class decides. */
export function modeAvailable(mode: NoteMode, windowClass: WindowClass, noteWidth?: number): boolean {
  if (mode !== 'split') {
    return true
  }
  return windowClass === 'expanded' && (noteWidth === undefined || noteWidth >= SPLIT_MIN_NOTE_PX)
}

export function availableModes(windowClass: WindowClass, noteWidth?: number): NoteMode[] {
  return MODES.filter((mode) => modeAvailable(mode, windowClass, noteWidth))
}

/**
 * What a note opens in with nothing remembered. Expanded is always Edit (the maintainer's call);
 * compact and medium open a saved note to read it, and a note the person just made through New note
 * in the editor, so they can start typing.
 */
export function defaultMode(windowClass: WindowClass, justCreated: boolean): NoteMode {
  if (windowClass === 'expanded') {
    return 'edit'
  }
  return justCreated ? 'edit' : 'read'
}

function asMode(value: unknown): NoteMode | null {
  return MODES.find((mode) => mode === value) ?? null
}

/**
 * The mode to show: the remembered one when it is a real mode this class offers, else the default.
 * A stored `split` at a class without it (a stale value, or a hand-edited one) lands on Edit rather
 * than the class default — the person was editing, so keep them there.
 *
 * A just-created note below expanded always opens in Edit: remembering Read must not make New note
 * land on a screen with nothing to type into.
 */
export function resolveMode(input: {
  windowClass: WindowClass
  stored: unknown
  justCreated: boolean
}): NoteMode {
  const { windowClass, stored, justCreated } = input
  if (justCreated && windowClass !== 'expanded') {
    return 'edit'
  }
  const remembered = asMode(stored)
  if (remembered === null) {
    return defaultMode(windowClass, justCreated)
  }
  return modeAvailable(remembered, windowClass) ? remembered : 'edit'
}

/** One key per class — compact and medium are different screens, so a different choice each. */
export function modeStorageKey(windowClass: WindowClass): string {
  return `kaya.noteMode.${windowClass}`
}

function defaultStorage(): Storage | null {
  try {
    return globalThis.localStorage ?? null
  } catch {
    // Merely *reading* `localStorage` throws in a sandboxed frame or with site data blocked.
    return null
  }
}

/** The remembered mode for a class, or `null` — never throws, whatever the storage does. */
export function readStoredMode(
  windowClass: WindowClass,
  storage: Storage | null = defaultStorage(),
): NoteMode | null {
  try {
    return asMode(storage?.getItem(modeStorageKey(windowClass)))
  } catch {
    return null
  }
}

/** Remember a choice for a class. A failure is swallowed: the choice still applies this session. */
export function writeStoredMode(
  windowClass: WindowClass,
  mode: NoteMode,
  storage: Storage | null = defaultStorage(),
): void {
  try {
    storage?.setItem(modeStorageKey(windowClass), mode)
  } catch {
    // Not remembered; the mode in memory is unaffected.
  }
}
