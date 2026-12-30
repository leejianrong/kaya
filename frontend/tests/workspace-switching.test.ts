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

const json = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

beforeEach(() => {
  host = document.createElement('div')
  document.body.append(host)
  auth.setToken(FAKE_TOKEN)
  globalThis.localStorage.clear()
  globalThis.history.pushState({}, '', '/')
  posted = null
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method ?? 'GET'
    if (url === '/api/v1/workspaces') {
      return json(WORKSPACES)
    }
    if (url === '/api/v1/notes' && method === 'GET') {
      return json({ notes: NOTES })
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
    expect(titles()).toEqual(['Roadmap'])
    expect(globalThis.localStorage.getItem(CONTAINER_KEY)).toBe('1')
    choose('personal')
    expect(titles()).toEqual(['Diary'])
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
    expect(titles()).toEqual(['Handbook'])
    expect(host.querySelector('[data-testid="new-note-button"]')).toBeNull()
  })
})
