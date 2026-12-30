// @vitest-environment jsdom
/** `LocalGraph.svelte` (KAY-206): the open note's neighbourhood, with a depth control. */

import { flushSync, mount, unmount } from 'svelte'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import LocalGraph from '../src/components/LocalGraph.svelte'
import * as auth from '../src/lib/auth'
import type { Note } from '../src/lib/types'
import { FAKE_TOKEN } from './token'

const NOTE: Note = {
  ref: 'NOTE-2',
  id: 2,
  title: 'Two',
  body: '',
  path: '',
  created_at: '2026-08-09T10:00:00+00:00',
  updated_at: '2026-08-09T10:00:00+00:00',
  workspace_id: null,
}
const GRAPH = {
  nodes: [1, 2, 3, 4].map((n) => ({ ref: `NOTE-${n}`, title: `Note ${n}`, path: '' })),
  edges: [
    { source: 'NOTE-1', target: 'NOTE-2' },
    { source: 'NOTE-2', target: 'NOTE-3' },
    { source: 'NOTE-3', target: 'NOTE-4' },
  ],
}

let host: HTMLDivElement
let instance: unknown
let asked: string[]
const realFetch = globalThis.fetch

beforeEach(() => {
  host = document.createElement('div')
  document.body.append(host)
  auth.setToken(FAKE_TOKEN)
  asked = []
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
    asked.push(String(input))
    return new Response(JSON.stringify(GRAPH), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  }) as unknown as typeof fetch
})

afterEach(() => {
  unmount(instance as never)
  host.remove()
  auth.clearToken()
  globalThis.fetch = realFetch
})

function refs(): string[] {
  return Array.from(host.querySelectorAll('svg a')).map((a) => a.getAttribute('href')!.slice(7))
}

describe('LocalGraph', () => {
  it('shows the open note and its direct links, then widens with the depth control', async () => {
    instance = mount(LocalGraph, { target: host, props: { note: NOTE, onexpired: () => {} } })
    await vi.waitFor(() => {
      flushSync()
      expect(host.querySelector('[data-testid="local-graph-canvas"]')).not.toBeNull()
    })
    expect(asked[0]).toContain('graph?workspace_id=personal')
    expect(refs().sort()).toEqual(['NOTE-1', 'NOTE-2', 'NOTE-3'])

    const depth = host.querySelector<HTMLInputElement>('[data-testid="local-graph-depth"]')!
    depth.value = '2'
    depth.dispatchEvent(new Event('input', { bubbles: true }))
    flushSync()
    expect(refs().sort()).toEqual(['NOTE-1', 'NOTE-2', 'NOTE-3', 'NOTE-4'])
    expect(host.querySelector('[data-testid="local-graph-depth-value"]')!.textContent).toBe('2')
  })

  it('asks for the note’s own workspace', async () => {
    instance = mount(LocalGraph, {
      target: host,
      props: { note: { ...NOTE, workspace_id: 7 }, onexpired: () => {} },
    })
    await vi.waitFor(() => expect(asked.length).toBeGreaterThan(0))
    expect(asked[0]).toContain('graph?workspace_id=7')
  })
})
