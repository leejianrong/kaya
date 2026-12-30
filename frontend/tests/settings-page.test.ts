// @vitest-environment jsdom
/**
 * `Settings.svelte` (KAN-1815) end to end against the ambient `fetch`, and its nav entry — the
 * same shape as `pandan-connect.test.ts`.
 */

import { createRawSnippet, flushSync, mount, unmount } from 'svelte'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import NavColumn from '../src/components/NavColumn.svelte'
import Settings from '../src/components/Settings.svelte'
import SettingsLayout from '../src/components/SettingsLayout.svelte'
import * as auth from '../src/lib/auth'
import type { Route } from '../src/lib/router'
import type { WindowClass } from '../src/lib/windowClass'
import { formatOnSave, resetPreferencesCache } from '../src/lib/preferences'
import { FAKE_TOKEN } from './token'

let host: HTMLDivElement
const mounted: unknown[] = []
const realFetch = globalThis.fetch

let stored: boolean
let calls: Array<{ url: string; method: string; body: unknown }>
let failWrites: boolean

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

beforeEach(() => {
  host = document.createElement('div')
  document.body.append(host)
  auth.setToken(FAKE_TOKEN)
  resetPreferencesCache()
  stored = true
  failWrites = false
  calls = []

  globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method ?? 'GET'
    const body = init?.body ? JSON.parse(init.body as string) : undefined
    calls.push({ url, method, body })

    if (url === '/api/v1/preferences' && method === 'GET') {
      return jsonResponse(200, { format_on_save: stored })
    }
    if (url === '/api/v1/preferences' && method === 'PATCH') {
      if (failWrites) {
        return jsonResponse(500, { error: { code: 'boom', message: 'could not store that' } })
      }
      stored = (body as { format_on_save: boolean }).format_on_save
      return jsonResponse(200, { format_on_save: stored })
    }
    return jsonResponse(404, { error: { code: 'not_found', message: `nothing fake at ${url}` } })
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

async function open(): Promise<HTMLInputElement> {
  mounted.push(mount(Settings, { target: host }))
  flushSync()
  await vi.waitFor(() =>
    expect(host.querySelector('[data-testid="format-on-save"]')).not.toBeNull(),
  )
  return host.querySelector<HTMLInputElement>('[data-testid="format-on-save"]')!
}

describe('the Settings page', () => {
  it('shows "Format on save" ON for an account that never chose', async () => {
    const toggle = await open()

    expect(toggle.checked).toBe(true)
    expect(host.textContent).toContain('Format on save')
  })

  it('says it governs browser saves only, and that CLI and MCP never format implicitly', async () => {
    await open()

    const help = host.querySelector('[data-testid="format-on-save-help"]')!.textContent!
    expect(help).toContain('browser')
    expect(help).toContain('CLI and MCP never format implicitly')
  })

  it("reflects the account's stored OFF choice after a reload", async () => {
    stored = false

    const toggle = await open()

    expect(toggle.checked).toBe(false)
  })

  it('writes the choice to the server and lets the next save see it without a refetch', async () => {
    const toggle = await open()

    toggle.click()
    await vi.waitFor(() => expect(stored).toBe(false))

    const writes = calls.filter((c) => c.method === 'PATCH')
    expect(writes).toEqual([{ url: '/api/v1/preferences', method: 'PATCH', body: { format_on_save: false } }])
    const readsBefore = calls.filter((c) => c.method === 'GET').length
    await vi.waitFor(async () => expect(await formatOnSave()).toBe(false))
    expect(calls.filter((c) => c.method === 'GET').length).toBe(readsBefore)
  })

  it('puts the toggle back and says why when the write fails', async () => {
    failWrites = true
    const toggle = await open()

    toggle.click()
    await vi.waitFor(() => expect(host.querySelector('[data-testid="problem"]')).not.toBeNull())

    expect(host.querySelector('[data-testid="problem"]')!.textContent).toContain(
      'could not store that',
    )
    expect(host.querySelector<HTMLInputElement>('[data-testid="format-on-save"]')!.checked).toBe(
      true,
    )
    expect(await formatOnSave()).toBe(true)
  })
})

describe('the nav column', () => {
  it('links Settings alongside Notes and Graph, active on /settings', () => {
    mounted.push(mount(NavColumn, { target: host, props: { route: { name: 'settings' } } }))
    flushSync()

    const link = host.querySelector<HTMLAnchorElement>('[data-testid="nav-item-settings"]')!
    expect(link.getAttribute('href')).toBe('/settings')
    expect(link.getAttribute('aria-current')).toBe('page')
    for (const other of ['notes', 'graph']) {
      expect(
        host.querySelector(`[data-testid="nav-item-${other}"]`)?.getAttribute('aria-current'),
      ).toBeNull()
    }
    expect(host.querySelector('[data-testid="nav-item-tokens"]')).toBeNull()
  })
})

describe('the Settings frame (KAY-207)', () => {
  function frame(route: Route, windowClass: WindowClass): HTMLElement {
    const child = createRawSnippet(() => ({ render: () => '<p data-testid="child">page</p>' }))
    mounted.push(mount(SettingsLayout, { target: host, props: { route, windowClass, children: child } }))
    flushSync()
    return host.querySelector<HTMLElement>('[data-testid="settings-frame"]')!
  }

  it('lists every category, linking the three pages that keep their own routes', () => {
    frame({ name: 'settings' }, 'expanded')

    const href = (id: string) =>
      host.querySelector(`[data-testid="settings-category-${id}"]`)?.getAttribute('href')
    expect(href('tokens')).toBe('/tokens')
    expect(href('pandan')).toBe('/pandan')
    expect(href('workspaces')).toBe('/workspaces')
    expect(href('editor')).toBe('/settings/editor')
  })

  it('shows both columns at medium and expanded, with the first category active on /settings', () => {
    const el = frame({ name: 'settings' }, 'medium')

    expect(el.dataset.screen).toBe('both')
    expect(host.querySelector('[data-testid="child"]')).not.toBeNull()
    expect(
      host.querySelector('[data-testid="settings-category-editor"]')?.getAttribute('aria-current'),
    ).toBe('page')
  })

  it('is the list alone on compact /settings, and the detail with a back button on a category', () => {
    expect(frame({ name: 'settings' }, 'compact').dataset.screen).toBe('list')
    expect(host.querySelector('[data-testid="child"]')).toBeNull()
    unmount(mounted.pop() as never)

    const el = frame({ name: 'tokens' }, 'compact')
    expect(el.dataset.screen).toBe('detail')
    expect(host.querySelector('[data-testid="settings-categories"]')).toBeNull()
    expect(host.querySelector('[data-testid="settings-back"]')?.getAttribute('href')).toBe('/settings')
  })
})

describe('the panes', () => {
  it('keeps Full-width reading under Appearance and Trash under Files & links', () => {
    mounted.push(mount(Settings, { target: host, props: { section: 'appearance' } }))
    flushSync()
    expect(host.querySelector('[data-testid="full-width-reading"]')).not.toBeNull()
    unmount(mounted.pop() as never)

    mounted.push(mount(Settings, { target: host, props: { section: 'files' } }))
    flushSync()
    expect(host.querySelector('[data-testid="settings-trash"]')?.getAttribute('href')).toBe('/trash')
  })

  it('lists the app shortcuts on Hotkeys', () => {
    mounted.push(mount(Settings, { target: host, props: { section: 'hotkeys' } }))
    flushSync()
    expect(host.querySelector('[data-testid="hotkeys"]')!.textContent).toContain('Show or hide the note list')
  })
})
