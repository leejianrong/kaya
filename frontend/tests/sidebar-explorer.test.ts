// @vitest-environment jsdom
/**
 * KAY-198: the Obsidian-style explorer in `Sidebar.svelte`: one tab stop with arrow-key movement,
 * the icon toolbar (sort, collapse all, auto-reveal) and what it remembers, the indented Move to…
 * list. The geometry (25px rows, 24px indent) is CSS and is checked by eye in the browser.
 */
import { flushSync, mount, unmount } from 'svelte'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import Sidebar from '../src/components/Sidebar.svelte'
import { EXPLORER_STORAGE_KEY } from '../src/lib/explorer'
import type { Route } from '../src/lib/router'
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

const NOTES: Note[] = [
  note('NOTE-1', 'journal/2026/a.md', 'Alpha'),
  note('NOTE-2', 'journal/b.md', 'Bravo'),
  note('NOTE-3', 'design/c.md', 'Charlie'),
  note('NOTE-4', 'top.md', 'Delta'),
]

let host: HTMLDivElement
const mounted: unknown[] = []

beforeEach(() => {
  host = document.createElement('div')
  document.body.append(host)
  localStorage.clear()
})

afterEach(() => {
  for (const instance of mounted.splice(0)) {
    unmount(instance as never)
  }
  host.remove()
})

function render(props: { notes?: Note[]; route?: Route; query?: string } = {}) {
  mounted.push(
    mount(Sidebar, {
      target: host,
      props: { notes: NOTES, route: { name: 'home' }, loading: false, onmove: vi.fn(async () => ({ ok: true, message: '' })), ...props },
    }),
  )
  flushSync()
}

const flush = async (): Promise<void> => {
  await Promise.resolve()
  await new Promise((resolve) => setTimeout(resolve, 0))
  flushSync()
}

const rowsOf = (): HTMLElement[] => Array.from(host.querySelectorAll<HTMLElement>('[data-row]'))
const ids = (): string[] => rowsOf().map((row) => row.dataset.id!)
const key = (row: HTMLElement, name: string): void => {
  row.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }))
  flushSync()
}
const tool = (id: string): HTMLButtonElement => host.querySelector<HTMLButtonElement>(`[data-testid="${id}"]`)!
const stored = (): Record<string, unknown> => JSON.parse(localStorage.getItem(EXPLORER_STORAGE_KEY) ?? '{}')

describe('one tab stop and arrow keys (KAY-187)', () => {
  it('makes exactly one row tabbable: the first, or the open note', () => {
    render()
    expect(rowsOf().filter((row) => row.tabIndex === 0).map((row) => row.dataset.id)).toEqual(['design'])
    unmount(mounted.pop() as never)
    host.innerHTML = ''
    render({ route: { name: 'note', ref: 'NOTE-2' } })
    expect(rowsOf().filter((row) => row.tabIndex === 0).map((row) => row.dataset.id)).toEqual(['NOTE-2'])
  })

  it('moves focus with Down, Up, Home and End, and the stop follows', () => {
    render()
    const first = rowsOf()[0]
    first.focus()
    key(first, 'ArrowDown')
    expect(document.activeElement).toBe(rowsOf()[1])
    expect(rowsOf()[1].tabIndex).toBe(0)
    expect(first.tabIndex).toBe(-1)
    key(rowsOf()[1], 'End')
    expect(document.activeElement).toBe(rowsOf().at(-1))
    key(rowsOf().at(-1)!, 'Home')
    expect(document.activeElement).toBe(first)
  })

  it('Left closes an open folder and Right opens it again', () => {
    render()
    const design = host.querySelector<HTMLElement>('[data-row="folder"][data-id="design"]')!
    design.focus()
    expect(design.getAttribute('aria-expanded')).toBe('true')
    key(design, 'ArrowLeft')
    expect(design.getAttribute('aria-expanded')).toBe('false')
    expect(ids()).not.toContain('NOTE-3')
    key(design, 'ArrowRight')
    expect(design.getAttribute('aria-expanded')).toBe('true')
    key(design, 'ArrowRight')
    expect(document.activeElement?.getAttribute('data-id')).toBe('NOTE-3')
    key(document.activeElement as HTMLElement, 'ArrowLeft')
    expect(document.activeElement).toBe(design)
  })

  it('does not take arrow keys from the rename field', () => {
    render()
    const row = rowsOf()[0]
    key(row, 'F2')
    const input = host.querySelector<HTMLInputElement>('input.rename')!
    const event = new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true, cancelable: true })
    input.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(false)
  })
})

describe('the toolbar and what it remembers (KAY-198)', () => {
  it('sorts from the menu and remembers the order', async () => {
    render()
    tool('sort-button').click()
    await flush()
    const radios = Array.from(host.querySelectorAll<HTMLElement>('[role="menuitemradio"]'))
    expect(radios).toHaveLength(6)
    expect(radios[0].getAttribute('aria-checked')).toBe('true')
    radios[1].click() // file name, Z to A
    flushSync()
    expect(ids().indexOf('journal')).toBeLessThan(ids().indexOf('design'))
    expect(stored().sort).toBe('name-desc')

    unmount(mounted.pop() as never)
    host.innerHTML = ''
    render()
    expect(ids().indexOf('journal')).toBeLessThan(ids().indexOf('design'))
  })

  it('collapses every folder, then expands them, and remembers the closed ones', () => {
    render()
    expect(tool('collapse-all-button').getAttribute('aria-label')).toBe('Collapse all')
    tool('collapse-all-button').click()
    flushSync()
    expect(ids()).toEqual(['design', 'journal', 'NOTE-4'])
    expect(tool('collapse-all-button').getAttribute('aria-label')).toBe('Expand all')
    expect((stored().closed as string[]).sort()).toEqual(['design', 'journal', 'journal/2026'])

    unmount(mounted.pop() as never)
    host.innerHTML = ''
    render()
    expect(ids()).toEqual(['design', 'journal', 'NOTE-4'])

    tool('collapse-all-button').click()
    flushSync()
    expect(ids()).toHaveLength(7)
  })

  it('auto-reveal opens the folders above the open note, once, and can be turned off', async () => {
    localStorage.setItem(EXPLORER_STORAGE_KEY, JSON.stringify({ closed: ['journal', 'journal/2026'] }))
    render({ route: { name: 'note', ref: 'NOTE-1' } })
    await flush()
    expect(ids()).toContain('NOTE-1')
    expect(tool('auto-reveal-button').getAttribute('aria-pressed')).toBe('true')

    // Closing it by hand sticks: a re-list does not reopen it.
    host.querySelector<HTMLElement>('[data-row="folder"][data-id="journal"]')!.click()
    flushSync()
    expect(ids()).not.toContain('NOTE-1')

    tool('auto-reveal-button').click()
    flushSync()
    expect(stored().autoReveal).toBe(false)
  })

  it('does not reveal when off', async () => {
    localStorage.setItem(
      EXPLORER_STORAGE_KEY,
      JSON.stringify({ autoReveal: false, closed: ['journal', 'journal/2026'] }),
    )
    render({ route: { name: 'note', ref: 'NOTE-1' } })
    await flush()
    expect(ids()).not.toContain('NOTE-1')
  })

  it('a search stays the flat ranked list, with no folders and no collapse', () => {
    render({ query: 'x' })
    expect(ids()).toEqual(['NOTE-1', 'NOTE-2', 'NOTE-3', 'NOTE-4'])
    expect(host.querySelector('[data-row="folder"]')).toBeNull()
    expect(tool('collapse-all-button').disabled).toBe(true)
    expect(host.querySelector('a[href="/notes/NOTE-1"] .sub')?.textContent).toBe('journal/2026/a.md')
  })
})

describe('Move to… as a tree (KAY-183)', () => {
  it('indents nested folders and shows the last segment, named by the full path', async () => {
    render()
    host.querySelector<HTMLElement>('[data-row="note"][data-id="NOTE-4"]')!
    const more = host.querySelector<HTMLElement>('[data-row="note"][data-id="NOTE-4"]')!.closest('li')!.querySelector<HTMLElement>(':scope > .more')!
    more.click()
    await flush()
    ;(host.querySelector('[role="menuitem"]') as HTMLElement).click() // Move to…
    await flush()
    const nested = host.querySelector<HTMLElement>('[role="menuitem"][aria-label="journal/2026"]')!
    expect(nested.textContent?.trim()).toBe('2026')
    expect(nested.style.getPropertyValue('--depth')).toBe('1')
  })
})
