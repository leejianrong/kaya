// @vitest-environment jsdom
/**
 * KAY-175 through the real `App`: the switcher scopes the list, create and search to one container,
 * the choice is remembered, and a viewer gets no create button. Same mocked-network harness as
 * `create-note.test.ts`.
 */
import { flushSync, mount, unmount } from 'svelte'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from '../src/App.svelte'
import * as auth from '../src/lib/auth'
import type { Note } from '../src/lib/types'
import { CONTAINER_KEY, type Workspace } from '../src/lib/workspaces'
import { FAKE_TOKEN } from './token'

const mk = (id: number, title: string, workspace_id: number | null): Note => ({
  ref: `NOTE-${id}`,
  id,
  title,
  body: '',
  path: `${title.toLowerCase()}.md`,
  created_at: '2026-10-01T00:00:00+00:00',
  updated_at: '2026-10-01T00:00:00.123456+00:00',
  workspace_id,
})

const NOTES = [mk(1, 'Diary', null), mk(2, 'Roadmap', 1), mk(3, 'Handbook', 2)]
const WORKSPACES: Workspace[] = [
  { id: 1, name: 'Team', role: 'owner', created_at: '', updated_at: '' },
  { id: 2, name: 'Docs', role: 'viewer', created_at: '', updated_at: '' },
]

let host: HTMLDivElement
const mounted: unknown[] = []
const realFetch = globalThis.fetch
let posted: unknown
let patched: unknown
let listed: string[]
let patchResponse: () => Response

const json = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

beforeEach(() => {
  host = document.createElement('div')
  document.body.append(host)
  auth.setToken(FAKE_TOKEN)
  globalThis.localStorage.clear()
  globalThis.history.pushState({}, '', '/')
  posted = null
  patched = null
  listed = []
  patchResponse = () => json({ ...mk(2, 'Roadmap', null) })
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method ?? 'GET'
    if (url === '/api/v1/workspaces') {
      return json(WORKSPACES)
    }
    if (url.startsWith('/api/v1/notes?') && method === 'GET') {
      listed.push(url)
      // The server filters (KAY-175): the mock does what the API does.
      const wanted = new URL(url, 'http://x').searchParams.get('workspace_id')
      const keep = NOTES.filter((n) => (wanted === 'personal' ? n.workspace_id === null : String(n.workspace_id) === wanted))
      return json({ notes: keep })
    }
    if (url.startsWith('/api/v1/notes/trash') || url.startsWith('/api/v1/graph')) {
      listed.push(url)
      return json(url.includes('graph') ? { nodes: [], edges: [] } : { notes: [], next_cursor: null })
    }
    if (url === '/api/v1/notes/NOTE-2' && method === 'PATCH') {
      patched = JSON.parse(String(init?.body))
      return patchResponse()
    }
    if (url === '/api/v1/notes' && method === 'POST') {
      posted = JSON.parse(String(init?.body))
      return json(mk(9, 'Untitled', 1), 201)
    }
    return json({ error: { code: 'not_found', message: `nothing fake at ${url}` } }, 404)
  }) as unknown as typeof fetch
})

afterEach(() => {
  for (const instance of mounted.splice(0)) {
    unmount(instance as never)
  }
  host.remove()
  auth.clearToken()
  globalThis.fetch = realFetch
  globalThis.localStorage.clear()
  globalThis.history.pushState({}, '', '/')
  vi.restoreAllMocks()
})

const titles = (): string[] =>
  [...host.querySelectorAll('[data-row="note"] .title')].map((el) => el.textContent?.trim() ?? '')

async function render(): Promise<void> {
  mounted.push(mount(App, { target: host, props: {} }))
  flushSync()
  await vi.waitFor(() => {
    flushSync()
    expect(host.querySelector('[data-testid="workspace-switcher"]')).not.toBeNull()
  })
}

function choose(value: string): void {
  const select = host.querySelector<HTMLSelectElement>('#workspace-select')!
  select.value = value
  select.dispatchEvent(new Event('change', { bubbles: true }))
  flushSync()
}

describe('the workspace switcher in the app', () => {
  it('starts in the personal space, showing only personal notes', async () => {
    await render()
    expect(titles()).toEqual(['Diary'])
  })

  it('shows one workspace at a time and remembers it', async () => {
    await render()
    choose('1')
    await vi.waitFor(() => expect(titles()).toEqual(['Roadmap']))
    expect(globalThis.localStorage.getItem(CONTAINER_KEY)).toBe('1')
    choose('personal')
    await vi.waitFor(() => expect(titles()).toEqual(['Diary']))
    expect(globalThis.localStorage.getItem(CONTAINER_KEY)).toBeNull()
  })

  it('restores the remembered workspace on load', async () => {
    globalThis.localStorage.setItem(CONTAINER_KEY, '1')
    await render()
    expect(titles()).toEqual(['Roadmap'])
  })

  it('falls back to personal when the remembered workspace is gone', async () => {
    globalThis.localStorage.setItem(CONTAINER_KEY, '77')
    await render()
    expect(titles()).toEqual(['Diary'])
    expect(globalThis.localStorage.getItem(CONTAINER_KEY)).toBeNull()
  })

  it('creates a note in the chosen workspace', async () => {
    await render()
    choose('1')
    host.querySelector<HTMLButtonElement>('[data-testid="new-note-button"]')!.click()
    await vi.waitFor(() => expect(posted).not.toBeNull())
    expect(posted).toMatchObject({ title: 'Untitled', workspace_id: 1 })
  })

  it('creates a personal note with no workspace_id', async () => {
    await render()
    host.querySelector<HTMLButtonElement>('[data-testid="new-note-button"]')!.click()
    await vi.waitFor(() => expect(posted).not.toBeNull())
    expect(posted).not.toHaveProperty('workspace_id')
  })

  it('offers a viewer no way to create', async () => {
    await render()
    choose('2')
    await vi.waitFor(() => expect(titles()).toEqual(['Handbook']))
    expect(host.querySelector('[data-testid="new-note-button"]')).toBeNull()
  })

  it('asks the server for one container, with a cursor-safe filter', async () => {
    await render()
    expect(listed).toContain('/api/v1/notes?workspace_id=personal')
    choose('1')
    await vi.waitFor(() => expect(listed).toContain('/api/v1/notes?workspace_id=1'))
  })

  it('shows the trash and the graph of the container chosen', async () => {
    globalThis.localStorage.setItem(CONTAINER_KEY, '1')
    globalThis.history.pushState({}, '', '/trash')
    await render()
    await vi.waitFor(() => expect(listed).toContain('/api/v1/notes/trash?workspace_id=1'))
    choose('personal')
    await vi.waitFor(() => expect(listed).toContain('/api/v1/notes/trash?workspace_id=personal'))
  })
})

describe('moving a note to another workspace (KAY-175)', () => {
  const menuMove = async (ref: string): Promise<void> => {
    host.querySelector<HTMLButtonElement>(`[data-row="note"][data-id="${ref}"]`)!
      .closest('li')!
      .querySelector<HTMLButtonElement>('[data-testid="row-menu-button"]')!
      .click()
    flushSync()
    const item = [...host.querySelectorAll<HTMLButtonElement>('[role="menuitem"]')].find((b) =>
      /Move to workspace/.test(b.textContent ?? ''),
    )
    item!.click()
    flushSync()
  }
  const moveItems = (): number =>
    [...host.querySelectorAll('[role="menuitem"]')].filter((b) => /Move to workspace/.test(b.textContent ?? '')).length

  it('is offered to an owner of the source with a destination, and asks first', async () => {
    globalThis.localStorage.setItem(CONTAINER_KEY, '1')
    await render()
    await vi.waitFor(() => expect(titles()).toEqual(['Roadmap']))
    await menuMove('NOTE-2')
    const dialog = host.querySelector('[data-testid="move-dialog"]')!
    expect(dialog.textContent).toContain('Move "Roadmap" from Team to Personal.')
    expect(dialog.textContent).toContain('This changes who can see it')
    expect(patched).toBeNull()
    host.querySelector<HTMLButtonElement>('[data-testid="move-confirm"]')!.click()
    await vi.waitFor(() => expect(patched).toEqual({ workspace_id: null }))
    await vi.waitFor(() => expect(host.querySelector('[data-testid="move-dialog"]')).toBeNull())
    expect(titles()).toEqual([])
    expect(host.querySelector('[data-testid="move-notice"]')?.textContent).toContain('Moved "Roadmap" to Personal.')
  })

  it('cancels without a request', async () => {
    globalThis.localStorage.setItem(CONTAINER_KEY, '1')
    await render()
    await vi.waitFor(() => expect(titles()).toEqual(['Roadmap']))
    await menuMove('NOTE-2')
    host.querySelector<HTMLButtonElement>('[data-testid="move-cancel"]')!.click()
    flushSync()
    expect(host.querySelector('[data-testid="move-dialog"]')).toBeNull()
    expect(patched).toBeNull()
    expect(titles()).toEqual(['Roadmap'])
  })

  it('keeps the dialog open and explains a 403', async () => {
    globalThis.localStorage.setItem(CONTAINER_KEY, '1')
    patchResponse = () => json({ error: { code: 'workspace_forbidden', message: 'raw' } }, 403)
    await render()
    await vi.waitFor(() => expect(titles()).toEqual(['Roadmap']))
    await menuMove('NOTE-2')
    host.querySelector<HTMLButtonElement>('[data-testid="move-confirm"]')!.click()
    await vi.waitFor(() => expect(host.querySelector('[data-testid="move-problem"]')).not.toBeNull())
    expect(host.querySelector('[data-testid="move-problem"]')!.textContent).toMatch(/cannot add notes to Personal/)
    expect(titles()).toEqual(['Roadmap'])
  })

  it('is absent from a note menu where the source is a workspace the caller only edits', async () => {
    WORKSPACES[0] = { ...WORKSPACES[0]!, role: 'editor' }
    try {
      globalThis.localStorage.setItem(CONTAINER_KEY, '1')
      await render()
      await vi.waitFor(() => expect(titles()).toEqual(['Roadmap']))
      host.querySelector<HTMLButtonElement>('[data-testid="row-menu-button"]')!.click()
      flushSync()
      expect(host.querySelector('[data-testid="row-menu"]')).not.toBeNull()
      expect(moveItems()).toBe(0)
    } finally {
      WORKSPACES[0] = { ...WORKSPACES[0]!, role: 'owner' }
    }
  })

  it('is absent when the caller belongs to no workspace', async () => {
    const original = [...WORKSPACES]
    WORKSPACES.length = 0
    try {
      await render().catch(() => {})
      await vi.waitFor(() => expect(titles()).toEqual(['Diary']))
      host.querySelector<HTMLButtonElement>('[data-testid="row-menu-button"]')!.click()
      flushSync()
      expect(moveItems()).toBe(0)
    } finally {
      WORKSPACES.push(...original)
    }
  })
})
