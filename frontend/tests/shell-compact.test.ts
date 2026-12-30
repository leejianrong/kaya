// @vitest-environment jsdom
/**
 * KAN-1818: the compact (<600px) shell. jsdom has no layout, so this asserts which regions the shell
 * *renders* (the list is a drawer over the note, the phone bar, the Links sheet);
 * `e2e/mobile.spec.ts` proves the widths in a real browser.
 */

import { flushSync, mount, unmount } from 'svelte'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from '../src/App.svelte'
import * as auth from '../src/lib/auth'
import { FAKE_TOKEN } from './token'

const NOTE = {
  ref: 'NOTE-6',
  id: 6,
  title: 'Weekly review',
  body: 'hello',
  path: 'journal/review.md',
  created_at: '2026-08-09T10:00:00+00:00',
  updated_at: '2026-08-09T10:00:00.123456+00:00',
  workspace_id: null,
}

/** jsdom has no `inert` reflection; Svelte assigns the property, so read the property. */
const inert = (el: Element): boolean => (el as HTMLElement & { inert?: boolean }).inert === true

let host: HTMLDivElement
let instance: unknown
const realFetch = globalThis.fetch
const realPathname = window.location.pathname

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function stubMatchMedia(width: number): void {
  vi.stubGlobal('matchMedia', (query: string) => {
    // Any other query (pointer, reduced motion) is asked by a component that mounted late: no match.
    const min = /min-width: (\d+)px/.exec(query)?.[1]
    return { matches: min !== undefined && width >= Number(min), addEventListener() {}, removeEventListener() {} }
  })
}

async function open(path: string, width: number): Promise<void> {
  stubMatchMedia(width)
  window.history.pushState({}, '', path)
  auth.setToken(FAKE_TOKEN)
  instance = mount(App, { target: host, props: {} })
  flushSync()
  await vi.waitFor(() => {
    flushSync()
    expect(host.querySelector('[data-testid="nav-column"]')).not.toBeNull()
  })
}

beforeEach(() => {
  host = document.createElement('div')
  document.body.append(host)
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input)
    if (url === '/api/v1/notes') {
      return json(200, { notes: [NOTE] })
    }
    if (url === '/api/v1/notes/NOTE-6') {
      return json(200, NOTE)
    }
    if (url.startsWith('/api/v1/notes/NOTE-6/')) {
      return json(200, { backlinks: [], versions: [], links: [] })
    }
    return json(404, { error: { code: 'not_found', message: `nothing fake at ${url}` } })
  }) as unknown as typeof fetch
})

afterEach(() => {
  localStorage.clear()
  unmount(instance as never)
  host.remove()
  auth.clearToken()
  vi.unstubAllGlobals()
  globalThis.fetch = realFetch
  window.history.pushState({}, '', realPathname)
})

describe('the compact shell', () => {
  it('opens on /: the explorer drawer is up over an empty note screen, with no navigation bar (KAY-209)', async () => {
    await open('/', 390)

    const drawer = host.querySelector<HTMLElement>('[data-testid="list-panel"]')!
    expect(drawer.classList.contains('open')).toBe(true)
    expect(drawer.getAttribute('role')).toBe('dialog')
    expect(inert(drawer)).toBe(false)
    expect(inert(host.querySelector('main')!)).toBe(true)
    expect(host.querySelector('[data-testid="new-note-button"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="search-input"]')).not.toBeNull()
    expect(host.querySelector('.nav-column')).toBeNull()
    // Every destination the bottom bar carried is in the drawer's foot.
    expect(
      [...host.querySelectorAll('[data-testid="nav-column"] [data-testid^="nav-item-"]')].map((el) =>
        el.getAttribute('data-testid'),
      ),
    ).toEqual(['nav-item-notes', 'nav-item-search', 'nav-item-graph', 'nav-item-settings'])
  })

  it('a note opens with the drawer closed and inert; the round button brings it back', async () => {
    await open('/notes/NOTE-6', 390)

    const drawer = host.querySelector<HTMLElement>('[data-testid="list-panel"]')!
    expect(drawer.classList.contains('open')).toBe(false)
    expect(inert(drawer)).toBe(true)
    expect(host.querySelector('main .split')).not.toBeNull()
    expect(host.querySelector('[data-testid="back-to-list"]')).toBeNull()

    const toggle = host.querySelector<HTMLButtonElement>('[data-testid="open-drawer"]')!
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    toggle.click()
    flushSync()
    expect(drawer.classList.contains('open')).toBe(true)
    expect(toggle.getAttribute('aria-expanded')).toBe('true')
    expect(inert(host.querySelector('[data-testid="phone-bar"]')!)).toBe(true)

    // Escape and the scrim close it; focus returns to the button.
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    flushSync()
    expect(drawer.classList.contains('open')).toBe(false)
    expect(host.querySelector('[data-testid="drawer-scrim"]')).toBeNull()
    await vi.waitFor(() => expect(document.activeElement).toBe(toggle))
    toggle.click()
    flushSync()
    host.querySelector<HTMLElement>('[data-testid="drawer-scrim"]')!.click()
    flushSync()
    expect(drawer.classList.contains('open')).toBe(false)
  })

  it('the switcher swaps Files for Search in place, and a link closes the drawer', async () => {
    await open('/notes/NOTE-6', 390)
    host.querySelector<HTMLButtonElement>('[data-testid="open-drawer"]')!.click()
    flushSync()

    expect(host.querySelector('.sidebar')).not.toBeNull()
    const search = host.querySelector<HTMLButtonElement>('[data-testid="nav-item-search"]')!
    search.click()
    flushSync()
    expect(search.getAttribute('aria-pressed')).toBe('true')
    expect(host.querySelector('.sidebar')).toBeNull()

    host.querySelector<HTMLAnchorElement>('[data-testid="nav-item-graph"]')!.click()
    await vi.waitFor(() => {
      flushSync()
      expect(window.location.pathname).toBe('/graph')
      expect(
        host.querySelector('[data-testid="list-panel"]')!.classList.contains('open'),
      ).toBe(false)
    })
  })

  it('the Read | Edit switch is in the phone bar, not above the note', async () => {
    await open('/notes/NOTE-6', 390)

    const bar = host.querySelector('[data-testid="phone-bar"]')!
    expect(bar.querySelector('[data-testid="mode-switch"]')).not.toBeNull()
    expect(host.querySelector('.mode-bar')).toBeNull()
  })

  it('keeps backlinks and history out of sight until the Links button opens the sheet (KAN-1827)', async () => {
    await open('/notes/NOTE-6', 390)

    expect(host.querySelector('.right-rail')).toBeNull()
    expect(host.querySelector('[role="dialog"]')).toBeNull()
    const links = host.querySelector<HTMLButtonElement>('[data-testid="toggle-details"]')!
    expect(links.getAttribute('aria-label')).toBe('Links and history')
    expect(links.getAttribute('title')).toBe('Links and history')
    expect(links.getAttribute('aria-expanded')).toBe('false')
    links.focus()
    links.click()
    flushSync()

    const sheet = host.querySelector<HTMLElement>('[role="dialog"]')!
    expect(sheet.getAttribute('aria-modal')).toBe('true')
    expect(sheet.getAttribute('aria-label')).toBe('Links and history')
    expect(sheet.querySelector('.right-rail')).not.toBeNull()
    expect(links.getAttribute('aria-expanded')).toBe('true')
    // Focus is inside the sheet, on the selected tab, and the page behind does not scroll.
    expect(sheet.contains(document.activeElement)).toBe(true)
    expect(document.activeElement?.getAttribute('role')).toBe('tab')
    expect(document.body.style.overflow).toBe('hidden')

    // Escape closes it, focus goes back to the button, the page scrolls again.
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    flushSync()
    expect(host.querySelector('[role="dialog"]')).toBeNull()
    expect(document.activeElement).toBe(links)
    expect(document.body.style.overflow).toBe('')
  })

  it('closes the sheet from the scrim and from the close button', async () => {
    await open('/notes/NOTE-6', 390)
    const links = host.querySelector<HTMLButtonElement>('[data-testid="toggle-details"]')!

    links.click()
    flushSync()
    host.querySelector<HTMLElement>('[data-testid="sheet-scrim"]')!.click()
    flushSync()
    expect(host.querySelector('[role="dialog"]')).toBeNull()

    links.click()
    flushSync()
    host.querySelector<HTMLElement>('[data-testid="sheet-close"]')!.click()
    flushSync()
    expect(host.querySelector('[role="dialog"]')).toBeNull()
  })

  it('switches tabs with the arrow keys, one tab stop at a time', async () => {
    await open('/notes/NOTE-6', 390)
    host.querySelector<HTMLButtonElement>('[data-testid="toggle-details"]')!.click()
    flushSync()
    const backlinks = host.querySelector<HTMLElement>('[data-testid="rail-tab-backlinks"]')!
    const history = host.querySelector<HTMLElement>('[data-testid="rail-tab-history"]')!
    expect(backlinks.getAttribute('tabindex')).toBe('0')
    expect(history.getAttribute('tabindex')).toBe('-1')

    backlinks.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }))
    flushSync()
    // KAY-206 put Graph between the two.
    const graph = host.querySelector<HTMLElement>('[data-testid="rail-tab-graph"]')!
    expect(graph.getAttribute('aria-selected')).toBe('true')
    graph.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }))
    flushSync()
    expect(history.getAttribute('aria-selected')).toBe('true')
    expect(document.activeElement).toBe(history)
    expect(host.querySelector('[role="tabpanel"]')!.getAttribute('aria-labelledby')).toBe(history.id)

    history.dispatchEvent(new KeyboardEvent('keydown', { key: 'Home', bubbles: true }))
    flushSync()
    expect(backlinks.getAttribute('aria-selected')).toBe('true')
  })

  it('closes the sheet when navigation happens, also from one note to another', async () => {
    await open('/notes/NOTE-6', 390)
    host.querySelector<HTMLButtonElement>('[data-testid="toggle-details"]')!.click()
    flushSync()
    expect(host.querySelector('[role="dialog"]')).not.toBeNull()

    // Another note, not the list: the surface is still a sheet there, so only the navigation rule
    // (not "there is no note any more") can be what closes it.
    window.history.pushState({}, '', '/notes/NOTE-9')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await vi.waitFor(() => {
      flushSync()
      expect(window.location.pathname).toBe('/notes/NOTE-9')
      expect(host.querySelector('[role="dialog"]')).toBeNull()
    })
  })

  it('opens a saved note in Read: the preview alone, the editor mounted but hidden (KAN-1819)', async () => {
    await open('/notes/NOTE-6', 390)

    expect(host.querySelector('.split')!.getAttribute('data-mode')).toBe('read')
    expect(host.querySelector('[data-testid="preview"]')).not.toBeNull()
    expect(host.querySelector('.pane.reading')).not.toBeNull()
    // Two segments: Split is absent below expanded, not disabled.
    expect(host.querySelector('[data-testid="mode-read"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="mode-edit"]')).not.toBeNull()
    expect(host.querySelector('[data-testid="mode-split"]')).toBeNull()
    expect(host.querySelector('[data-testid="toggle-preview"]')).toBeNull()
  })

  it('on expanded the pane is closed by default and the Links button toggles it (KAN-1827)', async () => {
    await open('/notes/NOTE-6', 1440)

    expect(host.querySelector('.sidebar')).not.toBeNull()
    expect(host.querySelector('main .split')).not.toBeNull()
    expect(host.querySelector('[data-testid="back-to-list"]')).toBeNull()
    expect(host.querySelector('.right-rail')).toBeNull()
    expect(host.querySelector('[role="dialog"]')).toBeNull()
    const links = host.querySelector<HTMLButtonElement>('[data-testid="toggle-details"]')!
    expect(links.getAttribute('aria-expanded')).toBe('false')
    expect(links.getAttribute('aria-controls')).toBe('supporting-pane')

    links.click()
    flushSync()
    expect(host.querySelector('#supporting-pane')).not.toBeNull()
    expect(links.getAttribute('aria-expanded')).toBe('true')
    expect(localStorage.getItem('kaya.supportPane.expanded')).toBe('open')

    links.click()
    flushSync()
    expect(host.querySelector('.right-rail')).toBeNull()
    expect(localStorage.getItem('kaya.supportPane.expanded')).toBe('closed')
  })

  it('on expanded a remembered open pane is open on arrival', async () => {
    localStorage.setItem('kaya.supportPane.expanded', 'open')
    await open('/notes/NOTE-6', 1440)

    expect(host.querySelector('#supporting-pane')).not.toBeNull()
    expect(
      host.querySelector('[data-testid="toggle-details"]')!.getAttribute('aria-expanded'),
    ).toBe('true')
  })

  it('at 1024px, opening the pane hides Split and shows Edit, and closing it brings Split back (KAY-179)', async () => {
    vi.stubGlobal('innerWidth', 1024)
    localStorage.setItem('kaya.noteMode.expanded', 'split')
    await open('/notes/NOTE-6', 1024)

    expect(host.querySelector('.split')!.getAttribute('data-mode')).toBe('split')
    expect(host.querySelector('[data-testid="mode-split"]')).not.toBeNull()

    host.querySelector<HTMLButtonElement>('[data-testid="toggle-details"]')!.click()
    flushSync()
    expect(host.querySelector('.split')!.getAttribute('data-mode')).toBe('edit')
    expect(host.querySelector('[data-testid="mode-split"]')).toBeNull()
    // Hidden, not forgotten: the remembered choice is untouched.
    expect(localStorage.getItem('kaya.noteMode.expanded')).toBe('split')

    host.querySelector<HTMLButtonElement>('[data-testid="toggle-details"]')!.click()
    flushSync()
    expect(host.querySelector('.split')!.getAttribute('data-mode')).toBe('split')
  })
})
