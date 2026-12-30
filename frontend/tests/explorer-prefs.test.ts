import { describe, expect, it } from 'vitest'

import {
  DEFAULT_EXPLORER,
  decodeExplorer,
  encodeExplorer,
  readStoredExplorer,
  writeStoredExplorer,
} from '../src/lib/explorer'

function memory(initial?: string): Storage {
  const data = new Map<string, string>(initial === undefined ? [] : [['kaya.explorer', initial]])
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
  } as unknown as Storage
}

describe('the explorer preferences', () => {
  it('defaults to name order, auto-reveal on and every folder open', () => {
    expect(decodeExplorer(null)).toEqual(DEFAULT_EXPLORER)
    expect(DEFAULT_EXPLORER).toEqual({ sort: 'name-asc', autoReveal: true, closed: [] })
  })

  it('round-trips a choice', () => {
    const prefs = { sort: 'modified-desc' as const, autoReveal: false, closed: ['a', 'a/b'] }
    expect(decodeExplorer(encodeExplorer(prefs))).toEqual(prefs)
    const storage = memory()
    writeStoredExplorer(prefs, storage)
    expect(readStoredExplorer(storage)).toEqual(prefs)
  })

  it('falls back field by field on malformed storage', () => {
    expect(decodeExplorer('not json')).toEqual(DEFAULT_EXPLORER)
    expect(decodeExplorer('[1]')).toEqual(DEFAULT_EXPLORER)
    expect(decodeExplorer(JSON.stringify({ sort: 'sideways', autoReveal: false, closed: ['x', 3, null] }))).toEqual({
      sort: 'name-asc',
      autoReveal: false,
      closed: ['x'],
    })
  })

  it('never throws on a storage that does', () => {
    const broken = {
      getItem: () => {
        throw new Error('blocked')
      },
      setItem: () => {
        throw new Error('blocked')
      },
    } as unknown as Storage
    expect(readStoredExplorer(broken)).toEqual(DEFAULT_EXPLORER)
    expect(() => writeStoredExplorer(DEFAULT_EXPLORER, broken)).not.toThrow()
  })
})
