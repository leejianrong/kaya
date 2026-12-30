/**
 * The folder tree, as a **view of the `path` column** and nothing else.
 *
 * ADR 0008: a note's identity is its `NOTE-n` ref, `path` is mutable metadata, and moving a note is a
 * `PATCH` to one column with no link rewriting. Two things follow, and they are the whole design of
 * this module:
 *
 * - **There is no folder table and there must never be one.** A folder here exists because some note
 *   has a path with that segment in it, and it stops existing the moment the last such note moves.
 *   Nothing is persisted, nothing is created, and a "create folder" affordance would be a lie about
 *   the schema.
 * - **A note is never keyed on its path.** Two notes may share one, a note may have none, and neither
 *   is a conflict — the ref tells them apart. So the leaves below carry whole `Note`s and the tree is
 *   free to be lossy about *paths* while being lossless about *notes*.
 *
 * That second property is the one worth a test rather than a sentence: `countNotes(buildTree(xs))`
 * equals `xs.length` for every corpus, which is what makes "a tree that silently drops a note" a red
 * build instead of a support question. It is asserted over the awkward shapes in
 * `tests/tree.test.ts`, and the awkward shapes are the point — two of the ten seeded notes have
 * `path: ''`.
 *
 * Pure functions, no DOM, no reactivity: `Sidebar.svelte` renders what comes out of here and decides
 * nothing about structure.
 */

import { folderOf, slugify } from './newNote'
import type { Note } from './types'

/** A path segment that some note lives under. Synthesised, never stored. */
export interface FolderNode {
  kind: 'folder'
  /** The segment itself, e.g. `2026`. */
  name: string
  /** The full prefix, e.g. `journal/2026` — a stable `{#each}` key and the collapse-state key. */
  key: string
  children: TreeNode[]
}

/** One note, at the end of its path. */
export interface NoteLeaf {
  kind: 'note'
  note: Note
  /**
   * The path's last segment, e.g. `weekly-review.md`, or `''` for a note with no path.
   *
   * Not the title: the title is what `Sidebar.svelte` shows as the row's name, and this is the
   * filename beside it. A row that showed only the title would make two notes called "Notes" in
   * different folders indistinguishable.
   */
  filename: string
}

export type TreeNode = FolderNode | NoteLeaf

/**
 * A whole tree: the roots, plus the notes that have no path at all.
 *
 * `unpathed` is a **separate field rather than a folder**, and this is the decision the card is most
 * exposed on. A note with `path: ''` is legitimate (ADR 0008) and two of the seeded notes are like
 * that. The two wrong answers are dropping them — losing notes silently, the worst failure available
 * here — and inventing a root folder named `''` or `/`, which claims the data says something it does
 * not. A named field forces `Sidebar.svelte` to render them under a label that reads as the *absence*
 * of a path rather than as a folder, and makes forgetting them a type error rather than an omission.
 */
export interface NoteTree {
  roots: TreeNode[]
  unpathed: Note[]
}

/**
 * Group notes by their path.
 *
 * Every awkward shape is decided here rather than discovered later:
 *
 * | Path | Where it goes |
 * |---|---|
 * | `journal/2026/08/weekly.md` | nested three deep, leaf `weekly.md` |
 * | `scratch.md` (no `/`) | a root-level leaf |
 * | `''` | `unpathed` |
 * | `'/'`, `'//'`, `'   '` | `unpathed` — there is no segment to name a folder with |
 * | `/design/deploy.md` (leading `/`) | same as `design/deploy.md` |
 * | `design/deploy/` (trailing `/`) | a leaf named `deploy` inside `design` |
 * | `design//deploy.md` (doubled) | same as `design/deploy.md` |
 * | two notes, one path | two leaves, side by side, told apart by ref |
 * | `a/b.md` and `a/b.md/c.md` | folder `a` holds a leaf `b.md` **and** a folder `b.md` |
 *
 * The last row is why folders and leaves are collected separately: a name is not a key across both
 * kinds, so a file and a directory sharing a name cannot overwrite each other. An empty or
 * whitespace-only segment is dropped, which is what collapses a leading, trailing or doubled slash
 * onto the plain form; a path that is *entirely* separators or blanks therefore has no segments left
 * and is `unpathed`, which is the same place `''` goes and the same thing it means.
 */
export function buildTree(
  notes: Note[],
  placeholders: readonly string[] = [],
  sort: SortOrder = 'name-asc',
): NoteTree {
  const root: Builder = { folders: new Map(), leaves: [] }
  const unpathed: Note[] = []

  // KAY-168: client-only empty folders (ADR 0008 amendment). They add folder nodes and never notes,
  // so `countNotes` is unaffected; a folder that real notes already create is simply the same node.
  for (const placeholder of placeholders) {
    let level = root
    let prefix = ''
    for (const segment of pathSegments(placeholder)) {
      prefix = prefix === '' ? segment : `${prefix}/${segment}`
      let next = level.folders.get(segment)
      if (next === undefined) {
        next = { folders: new Map(), leaves: [], key: prefix }
        level.folders.set(segment, next)
      }
      level = next
    }
  }

  for (const note of notes) {
    const segments = note.path.split('/').filter((segment) => segment.trim() !== '')
    if (segments.length === 0) {
      unpathed.push(note)
      continue
    }

    const filename = segments[segments.length - 1]
    let level = root
    let prefix = ''
    for (const segment of segments.slice(0, -1)) {
      prefix = prefix === '' ? segment : `${prefix}/${segment}`
      let next = level.folders.get(segment)
      if (next === undefined) {
        next = { folders: new Map(), leaves: [], key: prefix }
        level.folders.set(segment, next)
      }
      level = next
    }
    level.leaves.push({ kind: 'note', note, filename })
  }

  return { roots: finish(root, sort), unpathed: sortNotes(unpathed, sort) }
}

/** Every note in the tree, leaves and unpathed together. The lossless-about-notes invariant. */
export function countNotes(tree: NoteTree): number {
  const walk = (nodes: TreeNode[]): number =>
    nodes.reduce((total, node) => total + (node.kind === 'folder' ? walk(node.children) : 1), 0)
  return walk(tree.roots) + tree.unpathed.length
}

interface Builder {
  folders: Map<string, Builder>
  leaves: NoteLeaf[]
  key?: string
}

/** The explorer's sort orders (KAY-198). Date orders sort notes only; folders stay by name. */
export type SortOrder =
  | 'name-asc'
  | 'name-desc'
  | 'modified-desc'
  | 'modified-asc'
  | 'created-desc'
  | 'created-asc'

export const SORT_ORDERS: readonly { value: SortOrder; label: string }[] = [
  { value: 'name-asc', label: 'File name (A to Z)' },
  { value: 'name-desc', label: 'File name (Z to A)' },
  { value: 'modified-desc', label: 'Modified time (new to old)' },
  { value: 'modified-asc', label: 'Modified time (old to new)' },
  { value: 'created-desc', label: 'Created time (new to old)' },
  { value: 'created-asc', label: 'Created time (old to new)' },
]

/** What a note row shows as its name: the title, or the ref when the title is blank. */
export function noteLabel(note: Note): string {
  return note.title === '' ? note.ref : note.title
}

/** Alphabetical with digit runs read as numbers (`Note 2` before `Note 10`), as a file browser does. */
function naturalCompare(left: string, right: string): number {
  return left.localeCompare(right, undefined, { numeric: true })
}

function byTime(field: 'updated_at' | 'created_at', sign: 1 | -1) {
  return (left: Note, right: Note): number =>
    sign * (Date.parse(left[field]) - Date.parse(right[field])) || left.ref.localeCompare(right.ref)
}

function noteComparator(sort: SortOrder): (left: Note, right: Note) => number {
  switch (sort) {
    case 'modified-desc':
      return byTime('updated_at', -1)
    case 'modified-asc':
      return byTime('updated_at', 1)
    case 'created-desc':
      return byTime('created_at', -1)
    case 'created-asc':
      return byTime('created_at', 1)
    default: {
      const sign = sort === 'name-desc' ? -1 : 1
      return (left, right) =>
        sign * naturalCompare(noteLabel(left), noteLabel(right)) || left.ref.localeCompare(right.ref)
    }
  }
}

function sortNotes(notes: Note[], sort: SortOrder): Note[] {
  return [...notes].sort(noteComparator(sort))
}

/**
 * Turn the builder into sorted `TreeNode`s: folders first, then leaves.
 *
 * Folders before files is the convention every file browser uses, and the alternative — one
 * alphabetical run — puts `design/` between `apple.md` and `zebra.md` where nobody looks for it.
 * Leaves sort by the name the row *shows* (the title), then the ref, so two notes with the same
 * title have a stable order rather than a fetch-order-dependent one.
 */
function finish(level: Builder, sort: SortOrder): TreeNode[] {
  const sign = sort === 'name-desc' ? -1 : 1
  const folders: FolderNode[] = Array.from(level.folders.entries())
    .map(([name, child]) => ({
      kind: 'folder' as const,
      name,
      key: child.key ?? name,
      children: finish(child, sort),
    }))
    .sort((left, right) => sign * naturalCompare(left.name, right.name))

  const compare = noteComparator(sort)
  const leaves = [...level.leaves].sort((left, right) => compare(left.note, right.note))

  return [...folders, ...leaves]
}

/** How many notes sit anywhere under a folder: the count shown beside its name. */
export function folderCount(node: FolderNode): number {
  return node.children.reduce(
    (total, child) => total + (child.kind === 'folder' ? folderCount(child) : 1),
    0,
  )
}

/** Whether a note's filename is something other than its title's slug (worth a tooltip). */
export function filenameDiffers(note: Note): boolean {
  const segments = pathSegments(note.path)
  return segments.length > 0 && segments[segments.length - 1] !== `${slugify(note.title)}.md`
}

/** Every folder key that holds a note at `path`, outermost first (`a/b/c.md` gives `a`, `a/b`). */
export function ancestorFolders(path: string): string[] {
  const keys: string[] = []
  let prefix = ''
  for (const segment of pathSegments(folderOf(path))) {
    prefix = prefix === '' ? segment : `${prefix}/${segment}`
    keys.push(prefix)
  }
  return keys
}

/** One visible row of the explorer, in screen order: what arrow-key movement walks. */
export interface ExplorerRow {
  kind: 'note' | 'folder'
  /** The note's ref, or the folder's key. */
  id: string
  /** The enclosing folder's key, `''` at the top level. */
  parent: string
  /** Folders only: whether its children are showing. */
  open: boolean
}

export const rowKey = (row: Pick<ExplorerRow, 'kind' | 'id'>): string => `${row.kind}:${row.id}`

/** The rows the tree shows given which folders are closed; unpathed notes come last. */
export function visibleRows(tree: NoteTree, closed: ReadonlySet<string>): ExplorerRow[] {
  const rows: ExplorerRow[] = []
  const walk = (nodes: TreeNode[], parent: string): void => {
    for (const node of nodes) {
      if (node.kind === 'note') {
        rows.push({ kind: 'note', id: node.note.ref, parent, open: false })
        continue
      }
      const open = !closed.has(node.key)
      rows.push({ kind: 'folder', id: node.key, parent, open })
      if (open) {
        walk(node.children, node.key)
      }
    }
  }
  walk(tree.roots, '')
  for (const note of tree.unpathed) {
    rows.push({ kind: 'note', id: note.ref, parent: '', open: false })
  }
  return rows
}

/** A search's rows: the flat ranked list, no folders. */
export function noteRows(notes: readonly Note[]): ExplorerRow[] {
  return notes.map((note) => ({ kind: 'note', id: note.ref, parent: '', open: false }))
}

export type NavKey = 'ArrowDown' | 'ArrowUp' | 'ArrowLeft' | 'ArrowRight' | 'Home' | 'End'

export const NAV_KEYS: ReadonlySet<string> = new Set([
  'ArrowDown',
  'ArrowUp',
  'ArrowLeft',
  'ArrowRight',
  'Home',
  'End',
])

export type NavAction =
  | { type: 'focus'; row: ExplorerRow }
  | { type: 'toggle'; id: string; open: boolean }

/**
 * What an arrow key does on the focused row (the WAI-ARIA tree pattern): Up/Down/Home/End move,
 * Right opens a closed folder or steps into an open one, Left closes an open folder or steps out to
 * the parent. `null` when the key does nothing there.
 */
export function navigate(
  rows: readonly ExplorerRow[],
  from: Pick<ExplorerRow, 'kind' | 'id'>,
  key: NavKey,
): NavAction | null {
  const at = rows.findIndex((row) => row.kind === from.kind && row.id === from.id)
  if (at === -1) {
    return null
  }
  const row = rows[at]
  const focus = (index: number): NavAction | null =>
    rows[index] === undefined || index === at ? null : { type: 'focus', row: rows[index] }
  switch (key) {
    case 'ArrowDown':
      return focus(at + 1)
    case 'ArrowUp':
      return focus(at - 1)
    case 'Home':
      return focus(0)
    case 'End':
      return focus(rows.length - 1)
    case 'ArrowRight':
      if (row.kind !== 'folder') {
        return null
      }
      if (!row.open) {
        return { type: 'toggle', id: row.id, open: true }
      }
      return rows[at + 1]?.parent === row.id ? focus(at + 1) : null
    case 'ArrowLeft': {
      if (row.kind === 'folder' && row.open) {
        return { type: 'toggle', id: row.id, open: false }
      }
      const parent = rows.findIndex((found) => found.kind === 'folder' && found.id === row.parent)
      return row.parent === '' || parent === -1 ? null : focus(parent)
    }
  }
}

/** Segments of a path with blanks and doubled separators dropped, as `buildTree` reads one. */
export function pathSegments(path: string): string[] {
  return path.split('/').filter((segment) => segment.trim() !== '')
}

/** A note's filename: its path's last segment, or a slug of its title plus `.md` when it has none. */
export function fileNameOf(note: Note): string {
  const segments = pathSegments(note.path)
  return segments.length > 0 ? segments[segments.length - 1] : `${slugify(note.title)}.md`
}

/** The path a note gets when moved into `folder` (`''` is the top level): same filename, new folder. */
export function movePath(note: Note, folder: string): string {
  const dir = pathSegments(folder).join('/')
  return dir === '' ? fileNameOf(note) : `${dir}/${fileNameOf(note)}`
}

/**
 * Every folder a note could be moved into: each folder some note lives under (and every ancestor of
 * one), plus the client-only placeholders and their ancestors. Sorted, never containing `''`.
 */
export function folderTargets(notes: readonly Note[], placeholders: readonly string[] = []): string[] {
  const found = new Set<string>()
  const add = (folder: string): void => {
    let prefix = ''
    for (const segment of pathSegments(folder)) {
      prefix = prefix === '' ? segment : `${prefix}/${segment}`
      found.add(prefix)
    }
  }
  for (const note of notes) {
    add(folderOf(note.path))
  }
  for (const placeholder of placeholders) {
    add(placeholder)
  }
  return [...found].sort((left, right) => left.localeCompare(right))
}

export const FOLDER_NAME_MAX = 64

export type FolderNameCheck = { ok: true; name: string } | { ok: false; error: string }

/**
 * A folder name for one level: trimmed, non-blank, no `/`, not `.` or `..`, at most
 * {@link FOLDER_NAME_MAX} characters, and not already a sibling (compared case-insensitively, so two
 * folders cannot differ only by case in a sidebar where that reads as a duplicate).
 * `siblings` are the other folder names at that level; pass none of the one being renamed.
 */
export function validateFolderName(raw: string, siblings: readonly string[]): FolderNameCheck {
  const name = raw.trim()
  if (name === '') {
    return { ok: false, error: 'A folder needs a name.' }
  }
  if (name.includes('/')) {
    return { ok: false, error: 'A folder name cannot contain "/".' }
  }
  if (name === '.' || name === '..') {
    return { ok: false, error: `"${name}" is not a valid folder name.` }
  }
  if (name.length > FOLDER_NAME_MAX) {
    return { ok: false, error: `A folder name is at most ${FOLDER_NAME_MAX} characters.` }
  }
  if (siblings.some((sibling) => sibling.trim().toLowerCase() === name.toLowerCase())) {
    return { ok: false, error: `A folder called "${name}" already exists here.` }
  }
  return { ok: true, name }
}

/** The parent of a folder key (`a/b` -> `a`, `a` -> `''`). */
export function parentOf(key: string): string {
  return pathSegments(key).slice(0, -1).join('/')
}

/** The key of a folder called `name` inside `parent`. */
export function childKey(parent: string, name: string): string {
  const dir = pathSegments(parent).join('/')
  return dir === '' ? name : `${dir}/${name}`
}

/**
 * The names of the folders directly inside `parent` (`''` for the top level), in `tree`.
 * What {@link validateFolderName} wants as `siblings`.
 */
export function folderNamesIn(tree: NoteTree, parent: string): string[] {
  let level: TreeNode[] = tree.roots
  for (const segment of pathSegments(parent)) {
    const next = level.find((node) => node.kind === 'folder' && node.name === segment)
    if (next === undefined || next.kind !== 'folder') {
      return []
    }
    level = next.children
  }
  return level.flatMap((node) => (node.kind === 'folder' ? [node.name] : []))
}

/**
 * `path` with the leading whole segments `from` replaced by `to`, or `null` when `path` is not under
 * `from` (a path exactly equal to `from` is a leaf named like the folder and is not moved). The
 * client-side mirror of the backend's `app/folders.py:rewrite`, used to carry the collapse set and
 * placeholders across a rename. For a *folder key* pass `strict = false` so the key itself matches.
 */
export function renameFolderPrefix(
  path: string,
  from: string,
  to: string,
  strict = true,
): string | null {
  const have = pathSegments(path)
  const prefix = pathSegments(from)
  const under = strict ? have.length > prefix.length : have.length >= prefix.length
  if (!under || !prefix.every((segment, index) => have[index] === segment)) {
    return null
  }
  return [...pathSegments(to), ...have.slice(prefix.length)].join('/')
}

/** What a tree action (move, rename) reports back: a line to announce, and whether it worked. */
export interface Outcome {
  ok: boolean
  /** `''` means "say nothing" (a `401`, which `App` already handled by signing out). */
  message: string
}
