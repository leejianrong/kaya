/**
 * What the file explorer remembers (KAY-198): the sort order, whether the tree follows the open
 * note, and which folders are closed. A per-browser choice in `localStorage`, like the panel and
 * mode choices in `lib/shell.ts` and `lib/noteMode.ts`; unreadable or unwritable storage just means
 * the defaults. Pure codec plus two guarded storage calls, so the shape is unit-tested.
 */

import { SORT_ORDERS, type SortOrder } from './tree'

export interface ExplorerPrefs {
  sort: SortOrder
  /** Open the open note's folders and scroll its row into view when it changes. */
  autoReveal: boolean
  /** Keys of the folders the person closed. Open is the default, so a new folder starts open. */
  closed: string[]
}

export const EXPLORER_STORAGE_KEY = 'kaya.explorer'

/** A stored list can only grow with folders the person closed; cap it so it cannot grow forever. */
const MAX_CLOSED = 500

export const DEFAULT_EXPLORER: ExplorerPrefs = { sort: 'name-asc', autoReveal: true, closed: [] }

/** Anything malformed falls back field by field, so one bad key never discards the others. */
export function decodeExplorer(raw: string | null | undefined): ExplorerPrefs {
  let value: unknown
  try {
    value = raw == null ? null : JSON.parse(raw)
  } catch {
    value = null
  }
  const record = typeof value === 'object' && value !== null ? (value as Record<string, unknown>) : {}
  const sort = SORT_ORDERS.find((option) => option.value === record.sort)?.value
  return {
    sort: sort ?? DEFAULT_EXPLORER.sort,
    autoReveal: typeof record.autoReveal === 'boolean' ? record.autoReveal : DEFAULT_EXPLORER.autoReveal,
    closed: Array.isArray(record.closed)
      ? record.closed.filter((key): key is string => typeof key === 'string').slice(0, MAX_CLOSED)
      : [],
  }
}

export function encodeExplorer(prefs: ExplorerPrefs): string {
  return JSON.stringify({ ...prefs, closed: prefs.closed.slice(0, MAX_CLOSED) })
}

function defaultStorage(): Storage | null {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
}

/** The remembered choices, or the defaults. Never throws. */
export function readStoredExplorer(storage: Storage | null = defaultStorage()): ExplorerPrefs {
  try {
    return decodeExplorer(storage?.getItem(EXPLORER_STORAGE_KEY))
  } catch {
    return decodeExplorer(null)
  }
}

/** Remember them. A failure is swallowed: the choice still applies this session. */
export function writeStoredExplorer(
  prefs: ExplorerPrefs,
  storage: Storage | null = defaultStorage(),
): void {
  try {
    storage?.setItem(EXPLORER_STORAGE_KEY, encodeExplorer(prefs))
  } catch {
    // Not remembered.
  }
}
