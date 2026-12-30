/**
 * `lib/tree.ts`, over the awkward paths rather than the tidy ones.
 *
 * No DOM: `buildTree` is a pure function, so it runs in vitest's default `node` environment. That is
 * deliberate for the reason `lib/editor.ts` gives about the guards — the part most worth testing is
 * the part a jsdom document could most easily obscure.
 *
 * **The first test is the one that matters.** Everything else here says where a shape *goes*;
 * `countNotes` says nothing was **lost**, and it says it over the whole battery at once. A tree is a
 * view of a mutable metadata column (ADR 0008), so it is allowed to be lossy about paths and is never
 * allowed to be lossy about notes — a dropped row is the worst failure available to this card, because
 * it looks exactly like a note that was never created.
 */

import { describe, expect, it } from 'vitest'

import {
  ancestorFolders,
  buildTree,
  countNotes,
  filenameDiffers,
  folderCount,
  navigate,
  noteRows,
  visibleRows,
  type ExplorerRow,
  type NoteTree,
  type TreeNode,
} from '../src/lib/tree'
import type { Note } from '../src/lib/types'

function note(ref: string, path: string, title = `Title ${ref}`): Note {
  return {
    ref,
    id: Number.parseInt(ref.replace(/\D/g, ''), 10),
    title,
    body: '',
    path,
    created_at: '2026-08-09T10:00:00+00:00',
    updated_at: '2026-08-09T10:00:00.123456+00:00',
    workspace_id: null,
  }
}

/** Every awkward shape the card names, in one corpus, so the invariant covers them together. */
const AWKWARD: Note[] = [
  note('NOTE-1', 'journal/2026/08/weekly-review.md'),
  note('NOTE-2', 'design/deploy/k3d.md'),
  note('NOTE-3', 'scratch.md'),
  note('NOTE-4', ''),
  note('NOTE-5', ''),
  note('NOTE-6', '/leading.md'),
  note('NOTE-7', 'trailing/'),
  note('NOTE-8', 'doubled//slash.md'),
  note('NOTE-9', 'design/deploy/k3d.md'),
  note('NOTE-10', '/'),
  note('NOTE-11', '   '),
  note('NOTE-12', 'a/b/c/d/e/f/g/h/i/j/k/deep.md'),
]

/** Folder names at a level, in order. */
function folders(nodes: TreeNode[]): string[] {
  return nodes.filter((node) => node.kind === 'folder').map((node) => node.name)
}

/** Refs of the note leaves at a level, in order. */
function refs(nodes: TreeNode[]): string[] {
  return nodes.filter((node) => node.kind === 'note').map((node) => node.note.ref)
}

function child(nodes: TreeNode[], name: string): TreeNode[] {
  const found = nodes.find((node) => node.kind === 'folder' && node.name === name)
  if (found === undefined || found.kind !== 'folder') {
    throw new Error(`no folder ${name} in ${JSON.stringify(folders(nodes))}`)
  }
  return found.children
}

describe('buildTree never loses a note', () => {
  it('accounts for every note in the corpus, whatever its path looks like', () => {
    // The property, not a symptom. If a segment rule, a sort or a group ever swallows a row, this is
    // the assertion that says so — and it keeps saying so for shapes nobody has thought of yet,
    // because it counts rather than enumerating.
    expect(countNotes(buildTree(AWKWARD))).toBe(AWKWARD.length)
  })

  it('accounts for every note when *every* path is empty', () => {
    const all = [note('NOTE-1', ''), note('NOTE-2', ''), note('NOTE-3', '')]
    const tree = buildTree(all)

    expect(countNotes(tree)).toBe(3)
    expect(tree.roots).toEqual([])
    expect(tree.unpathed.map((found) => found.ref)).toEqual(['NOTE-1', 'NOTE-2', 'NOTE-3'])
  })

  it('is empty rather than broken with no notes at all', () => {
    expect(buildTree([])).toEqual<NoteTree>({ roots: [], unpathed: [] })
  })
})

describe('where each awkward path goes', () => {
  const tree = buildTree(AWKWARD)

  it('puts a note with no path in `unpathed`, and never in a folder', () => {
    // ADR 0008: `path` is mutable metadata and identity is the ref, so `''` is a legitimate note.
    // Two of the ten seeded notes are like this. The failure this pins is a phantom root folder
    // named `''` — which is why the assertion is about `roots` as well as about `unpathed`.
    expect(tree.unpathed.map((found) => found.ref)).toEqual([
      'NOTE-4',
      'NOTE-5',
      'NOTE-10',
      'NOTE-11',
    ])
    expect(folders(tree.roots)).not.toContain('')
    for (const name of folders(tree.roots)) {
      expect(name.trim()).not.toBe('')
    }
  })

  it('treats a path that is only separators or blanks as no path at all', () => {
    // `'/'` and `'   '` have no segment to name a folder with, so they mean the same thing `''` does.
    for (const path of ['/', '//', '   ', ' / ']) {
      const single = buildTree([note('NOTE-1', path)])
      expect(single.roots).toEqual([])
      expect(single.unpathed).toHaveLength(1)
    }
  })

  it('puts a path with no slash at the root', () => {
    // `scratch.md` has a path and is *not* the same state as `path: ''` — which is exactly why the
    // two are rendered in different places.
    expect(refs(tree.roots)).toContain('NOTE-3')
  })

  it('collapses a leading, trailing or doubled slash onto the plain form', () => {
    expect(refs(tree.roots)).toContain('NOTE-6')
    expect(refs(child(tree.roots, 'doubled'))).toEqual(['NOTE-8'])
    // `trailing/` has one segment, so that segment is the filename and there is no folder.
    expect(folders(tree.roots)).not.toContain('trailing')
    expect(refs(tree.roots)).toContain('NOTE-7')
  })

  it('nests as deep as the path says', () => {
    expect(refs(child(child(child(tree.roots, 'journal'), '2026'), '08'))).toEqual(['NOTE-1'])
    expect(countNotes({ roots: child(tree.roots, 'a'), unpathed: [] })).toBe(1)
  })

  it('keeps two notes that share one path side by side', () => {
    // Identity is the ref (ADR 0008), so a shared path is not a collision and neither row may win.
    expect(refs(child(child(tree.roots, 'design'), 'deploy'))).toEqual(['NOTE-2', 'NOTE-9'])
  })

  it('lets a file name and a folder name be the same string', () => {
    // `a/b.md` and `a/b.md/c.md`. Folders and leaves are separate collections, so neither overwrites
    // the other — a single name-keyed map would have lost one of them.
    const tree2 = buildTree([note('NOTE-1', 'a/b.md'), note('NOTE-2', 'a/b.md/c.md')])
    const inA = child(tree2.roots, 'a')

    expect(folders(inA)).toEqual(['b.md'])
    expect(refs(inA)).toEqual(['NOTE-1'])
    expect(refs(child(inA, 'b.md'))).toEqual(['NOTE-2'])
    expect(countNotes(tree2)).toBe(2)
  })
})

describe('order and labelling', () => {
  it('puts folders before leaves and sorts each group by name', () => {
    const tree = buildTree([
      note('NOTE-1', 'zebra.md', 'Zebra'),
      note('NOTE-2', 'design/a.md'),
      note('NOTE-3', 'apple.md', 'Apple'),
      note('NOTE-4', 'archive/a.md'),
    ])

    // Leaves sort by the title the row shows, not the filename.
    expect(tree.roots.map((node) => (node.kind === 'folder' ? `${node.name}/` : node.note.title))).toEqual([
      'archive/',
      'design/',
      'Apple',
      'Zebra',
    ])
  })

  it('gives a folder its full prefix as a key, so two `2026`s are distinct', () => {
    const tree = buildTree([note('NOTE-1', 'journal/2026/a.md'), note('NOTE-2', 'archive/2026/b.md')])
    const keys = tree.roots.flatMap((node) =>
      node.kind === 'folder' ? node.children.filter((c) => c.kind === 'folder').map((c) => c.key) : [],
    )

    expect(keys).toEqual(['archive/2026', 'journal/2026'])
  })

  it("labels a leaf with the path's last segment", () => {
    const tree = buildTree([note('NOTE-1', 'journal/2026/08/weekly-review.md')])
    const leaf = child(child(child(tree.roots, 'journal'), '2026'), '08')[0]

    expect(leaf.kind === 'note' && leaf.filename).toBe('weekly-review.md')
  })

  it('labels an unpathed note with an empty filename rather than inventing one', () => {
    // Nothing here fabricates a name for a note that has no path. `Sidebar.svelte` shows the ref.
    const tree = buildTree([note('NOTE-1', '')])
    expect(tree.unpathed).toHaveLength(1)
    expect(tree.roots).toEqual([])
  })
})

describe('sort orders (KAY-198)', () => {
  const dated = (ref: string, path: string, title: string, created: string, updated: string): Note => ({
    ...note(ref, path, title),
    created_at: created,
    updated_at: updated,
  })
  const SET = [
    dated('NOTE-1', 'a.md', 'Note 10', '2026-01-03T00:00:00Z', '2026-03-01T00:00:00Z'),
    dated('NOTE-2', 'b.md', 'Note 2', '2026-01-01T00:00:00Z', '2026-05-01T00:00:00Z'),
    dated('NOTE-3', 'c.md', 'Apple', '2026-01-02T00:00:00Z', '2026-04-01T00:00:00Z'),
  ]
  const titles = (order: Parameters<typeof buildTree>[2]): string[] =>
    buildTree(SET, [], order).roots.flatMap((node) => (node.kind === 'note' ? [node.note.title] : []))

  it('orders names naturally, and reverses them', () => {
    expect(titles('name-asc')).toEqual(['Apple', 'Note 2', 'Note 10'])
    expect(titles('name-desc')).toEqual(['Note 10', 'Note 2', 'Apple'])
  })

  it('orders by modified and created time', () => {
    expect(titles('modified-desc')).toEqual(['Note 2', 'Apple', 'Note 10'])
    expect(titles('modified-asc')).toEqual(['Note 10', 'Apple', 'Note 2'])
    expect(titles('created-desc')).toEqual(['Note 10', 'Apple', 'Note 2'])
    expect(titles('created-asc')).toEqual(['Note 2', 'Apple', 'Note 10'])
  })

  it('keeps folders before notes, by name, under a date order', () => {
    const mixed = buildTree([...SET, note('NOTE-4', 'zeta/x.md'), note('NOTE-5', 'beta/x.md')], [], 'modified-desc')
    expect(mixed.roots.map((node) => (node.kind === 'folder' ? node.name : node.note.title))).toEqual([
      'beta',
      'zeta',
      'Note 2',
      'Apple',
      'Note 10',
    ])
  })
})

describe('explorer helpers (KAY-198)', () => {
  const tree = buildTree([
    note('NOTE-1', 'a/b/one.md'),
    note('NOTE-2', 'a/two.md'),
    note('NOTE-3', 'top.md'),
    note('NOTE-4', ''),
  ])

  it('counts every note under a folder, however deep', () => {
    const a = tree.roots[0]
    expect(a.kind === 'folder' && folderCount(a)).toBe(2)
  })

  it('lists the folders above a note, outermost first', () => {
    expect(ancestorFolders('a/b/one.md')).toEqual(['a', 'a/b'])
    expect(ancestorFolders('top.md')).toEqual([])
    expect(ancestorFolders('')).toEqual([])
  })

  it('says when a filename is not the title slug', () => {
    expect(filenameDiffers({ ...note('NOTE-1', 'a/my-note.md', 'My note') })).toBe(false)
    expect(filenameDiffers({ ...note('NOTE-1', 'a/other.md', 'My note') })).toBe(true)
    expect(filenameDiffers({ ...note('NOTE-1', '', 'My note') })).toBe(false)
  })

  describe('arrow-key movement', () => {
    const rows = (closed: string[] = []): ExplorerRow[] => visibleRows(tree, new Set(closed))
    const ids = (list: ExplorerRow[]): string[] => list.map((row) => `${row.kind}:${row.id}`)

    it('walks the visible rows in screen order, unpathed last', () => {
      expect(ids(rows())).toEqual(['folder:a', 'folder:a/b', 'note:NOTE-1', 'note:NOTE-2', 'note:NOTE-3', 'note:NOTE-4'])
      expect(ids(rows(['a']))).toEqual(['folder:a', 'note:NOTE-3', 'note:NOTE-4'])
    })

    it('moves with Up, Down, Home and End and stops at the ends', () => {
      const r = rows()
      const at = (key: Parameters<typeof navigate>[2], id: string, kind: 'note' | 'folder' = 'note') => navigate(r, { kind, id }, key)
      expect(at('ArrowDown', 'NOTE-1')).toMatchObject({ type: 'focus', row: { id: 'NOTE-2' } })
      expect(at('ArrowUp', 'NOTE-2')).toMatchObject({ type: 'focus', row: { id: 'NOTE-1' } })
      expect(at('Home', 'NOTE-3')).toMatchObject({ row: { id: 'a' } })
      expect(at('End', 'NOTE-1')).toMatchObject({ row: { id: 'NOTE-4' } })
      expect(at('ArrowUp', 'a', 'folder')).toBeNull()
      expect(at('ArrowDown', 'NOTE-4')).toBeNull()
    })

    it('Right opens a closed folder, then steps into it; Left closes, then steps out', () => {
      const closedRows = rows(['a'])
      expect(navigate(closedRows, { kind: 'folder', id: 'a' }, 'ArrowRight')).toEqual({ type: 'toggle', id: 'a', open: true })
      const openRows = rows()
      expect(navigate(openRows, { kind: 'folder', id: 'a' }, 'ArrowRight')).toMatchObject({ type: 'focus', row: { id: 'a/b' } })
      expect(navigate(openRows, { kind: 'folder', id: 'a' }, 'ArrowLeft')).toEqual({ type: 'toggle', id: 'a', open: false })
      expect(navigate(openRows, { kind: 'note', id: 'NOTE-1' }, 'ArrowLeft')).toMatchObject({ row: { id: 'a/b' } })
      expect(navigate(closedRows, { kind: 'folder', id: 'a' }, 'ArrowLeft')).toBeNull()
      expect(navigate(openRows, { kind: 'note', id: 'NOTE-1' }, 'ArrowRight')).toBeNull()
    })

    it('a search is a flat list with no folders', () => {
      expect(ids(noteRows([note('NOTE-9', 'x/y.md')]))).toEqual(['note:NOTE-9'])
    })
  })
})
