// @vitest-environment jsdom
/**
 * `TrashView.svelte` (KAY-139): the trash list with Restore and a two-step "Delete forever".
 * Same harness as `graph-view.test.ts`: Svelte's own `mount`/`flushSync`, a faked `fetch`, and
 * `vi.waitFor` for every settle.
 */

import { flushSync, mount, unmount } from 'svelte'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import TrashView from '../src/components/TrashView.svelte'
import * as auth from '../src/lib/auth'
import { FAKE_TOKEN } from './token'

function trashed(ref: string, title: string) {
  return {
    ref,
    id: 1,
    title,
    body: '',
    path: '',
    created_at: '2026-12-24T00:00:00Z',
    updated_at: '2026-12-24T00:00:00Z',
    workspace_id: null,
    deleted_at: '2026-12-25T07:00:00Z',
  }
}

let host: HTMLDivElement
const mounted: unknown[] = []
const realFetch = globalThis.fetch
let requests: { url: string; method: string }[]
let list: ReturnType<typeof trashed>[]

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

beforeEach(() => {
  host = document.createElement('div')
  document.body.append(host)
  auth.setToken(FAKE_TOKEN)
  requests = []
  list = [trashed('NOTE-2', 'Second'), trashed('NOTE-1', 'First')]
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method ?? 'GET'
    requests.push({ url, method })
    if (url === '/api/v1/notes/trash?workspace_id=personal') {
      return json({ notes: list, next_cursor: null })
    }
    if (url.endsWith('/restore')) {
      return json({ ...list[0], deleted_at: undefined })
    }
    if (url.endsWith('/purge')) {
      return new Response(null, { status: 204 })
    }
    return json({ error: { code: 'not_found', message: url } }, 404)
  }) as unknown as typeof fetch
})

afterEach(() => {
  for (const instance of mounted.splice(0)) {
    unmount(instance as never)
  }
  host.remove()
  auth.clearToken()
  globalThis.fetch = realFetch
})

function render() {
  const restored: string[] = []
  const expired: string[] = []
  mounted.push(
    mount(TrashView, {
      target: host,
      props: {
        container: null,
        onrestored: (ref: string) => restored.push(ref),
        onexpired: (reason: string) => expired.push(reason),
      },
    }),
  )
  flushSync()
  return { restored, expired }
}

async function rows(): Promise<HTMLElement[]> {
  let found: HTMLElement[] = []
  await vi.waitFor(() => {
    flushSync()
    found = Array.from(host.querySelectorAll<HTMLElement>('[data-testid="trash-row"]'))
    expect(found.length).toBeGreaterThan(0)
  })
  return found
}

describe('TrashView', () => {
  it('lists the trashed notes with their titles', async () => {
    render()
    const found = await rows()

    expect(found.map((row) => row.textContent)).toEqual([
      expect.stringContaining('Second'),
      expect.stringContaining('First'),
    ])
  })

  it('says so when the trash is empty', async () => {
    list = []
    render()

    await vi.waitFor(() => {
      flushSync()
      expect(host.querySelector('[data-testid="trash-empty"]')).not.toBeNull()
    })
  })

  it('restores a note, reports it, and drops the row', async () => {
    const { restored } = render()
    const [first] = await rows()

    first.querySelector<HTMLButtonElement>('[data-testid="trash-restore"]')!.click()

    await vi.waitFor(() => {
      flushSync()
      expect(restored).toEqual(['NOTE-2'])
    })
    expect(requests.at(-1)).toEqual({ url: '/api/v1/notes/NOTE-2/restore', method: 'POST' })
    expect(host.querySelectorAll('[data-testid="trash-row"]')).toHaveLength(1)
  })

  it('purges only on the second click', async () => {
    render()
    const [first] = await rows()
    const button = first.querySelector<HTMLButtonElement>('[data-testid="trash-purge"]')!

    button.click()
    flushSync()

    expect(requests.filter((r) => r.method === 'DELETE')).toEqual([])
    expect(button.textContent).toContain('Confirm')

    button.click()
    await vi.waitFor(() => {
      flushSync()
      expect(host.querySelectorAll('[data-testid="trash-row"]')).toHaveLength(1)
    })
    expect(requests.at(-1)).toEqual({ url: '/api/v1/notes/NOTE-2/purge', method: 'DELETE' })
  })

  it('hands a 401 to the app instead of explaining it', async () => {
    globalThis.fetch = vi.fn(async () =>
      json({ error: { code: 'authentication_required', message: 'sign in' } }, 401),
    ) as unknown as typeof fetch
    const { expired } = render()

    await vi.waitFor(() => expect(expired).toHaveLength(1))
  })
})
