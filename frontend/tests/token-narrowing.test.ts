import { describe, expect, it } from 'vitest'

import {
  describeNarrowing,
  narrowingOf,
  reachesNothing,
  selectionOf,
  UNNARROWED,
} from '../src/lib/tokenNarrowing'

describe('selectionOf / narrowingOf', () => {
  it('no narrowing round-trips to no narrowing', () => {
    expect(narrowingOf(selectionOf(undefined), [1, 2])).toEqual(UNNARROWED)
    expect(narrowingOf(selectionOf(UNNARROWED), [1, 2])).toEqual(UNNARROWED)
  })

  it('keeps only ids the account still has', () => {
    const selection = selectionOf({ workspace_allow: [1, 99], allow_personal: false })

    expect(narrowingOf(selection, [1, 2])).toEqual({ workspace_allow: [1], allow_personal: false })
  })
})

describe('reachesNothing', () => {
  it('is true only for no workspaces and no personal notes', () => {
    expect(reachesNothing({ workspace_allow: [], allow_personal: false })).toBe(true)
    expect(reachesNothing({ workspace_allow: [], allow_personal: true })).toBe(false)
    expect(reachesNothing({ workspace_allow: null, allow_personal: false })).toBe(false)
  })
})

describe('describeNarrowing', () => {
  const names = new Map([[7, 'Platform']])

  it('says so when nothing is narrowed, including for an older token with no fields', () => {
    expect(describeNarrowing(undefined)).toBe('All notes and workspaces')
    expect(describeNarrowing({ workspace_allow: null, allow_personal: true })).toBe(
      'All notes and workspaces',
    )
  })

  it('names the workspaces, falling back to the id', () => {
    expect(describeNarrowing({ workspace_allow: [7, 8], allow_personal: false }, names)).toBe(
      'Only Platform, workspace 8',
    )
    expect(describeNarrowing({ workspace_allow: [], allow_personal: true }, names)).toBe(
      'Only personal notes',
    )
    expect(describeNarrowing({ workspace_allow: null, allow_personal: false }, names)).toBe(
      'All workspaces, not personal notes',
    )
  })
})
