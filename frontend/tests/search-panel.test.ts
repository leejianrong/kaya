// @vitest-environment jsdom
/** `SearchPanel.svelte` (KAY-205): query box, hints, grouped results with context, keyboard. */
import { flushSync, mount, unmount } from 'svelte'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import SearchPanel from '../src/components/SearchPanel.svelte'
import SidebarChrome from '../src/components/SidebarChrome.svelte'
import Sidebar from '../src/components/Sidebar.svelte'
import type { Note } from '../src/lib/types'

function hit(ref: string, title: string, path: string, lines: string[] = []): Note {
  return {
    ref,
    id: Number(ref.replace(/\D/g, '')),
    title,
    body: '',
    path,
    created_at: '2026-08-09T10:00:00+00:00',
    updated_at: '2026-08-09T10:00:00.123456+00:00',
    workspace_id: null,
    context: lines.map((text) => ({ text, marks: [[0, 3]] })),
  }
}

const HITS = [
  hit('NOTE-2', 'Deploy plan', 'projects/kaya/plan.md', ['run the deploy now']),
  hit('NOTE-1', 'Runbook', 'ops/runbook.md'),
]

let host: HTMLDivElement
const mounted: unknown[] = []
let fetchMock: ReturnType<typeof vi.fn>

beforeEach(() => {
  host = document.createElement('div')
  document.body.append(host)
  fetchMock = vi.fn(async () => new Response(JSON.stringify({ notes: HITS, next_cursor: null })))
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  for (const instance of mounted.splice(0)) unmount(instance as never)
  host.remove()
  vi.unstubAllGlobals()
})

function render() {
  mounted.push(
    mount(SearchPanel, {
      target: host,
      props: { route: { name: 'home' }, container: null, delay: 0 },
    }),
  )
  flushSync()
}

const input = () => host.querySelector<HTMLInputElement>('[data-testid="search-panel-input"]')!

async function type(value: string): Promise<void> {
  input().value = value
  input().dispatchEvent(new Event('input', { bubbles: true }))
  flushSync()
  await new Promise((resolve) => setTimeout(resolve, 10))
  flushSync()
}

describe('SearchPanel', () => {
  it('shows the operator hints and the empty state before anything is typed', () => {
    render()
    expect(host.querySelectorAll('[data-testid="search-hints"] button')).toHaveLength(4)
    expect(host.querySelector('[data-testid="search-empty"]')).not.toBeNull()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('focuses the box on open', () => {
    render()
    expect(document.activeElement).toBe(input())
  })

  it('sends the raw query (operators included) and groups results by note with context', async () => {
    render()
    await type('deploy path:projects')

    const url = String(fetchMock.mock.calls[0][0])
    expect(decodeURIComponent(url)).toContain('q=deploy path:projects')
    const results = host.querySelectorAll('[data-testid="search-result"]')
    expect(results).toHaveLength(2)
    expect(results[0].textContent).toContain('Deploy plan')
    expect(results[0].textContent).toContain('projects/kaya/plan.md')
    expect(results[0].querySelector('mark')?.textContent).toBe('run')
    expect(host.querySelector('[data-testid="search-count"]')?.textContent).toBe('2 results')
  })

  it('does not search for a blank query', async () => {
    render()
    await type('   ')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('says so when nothing matches', async () => {
    fetchMock.mockImplementation(async () => new Response(JSON.stringify({ notes: [], next_cursor: null })))
    render()
    await type('zzz')
    expect(host.querySelector('[data-testid="search-none"]')?.textContent).toContain('zzz')
  })

  it('moves the active result with the arrows', async () => {
    render()
    await type('deploy')
    const active = () => host.querySelector('[role="option"][aria-selected="true"]')?.id
    expect(active()).toBe('search-result-0')

    input().dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }))
    flushSync()
    expect(active()).toBe('search-result-1')
    expect(input().getAttribute('aria-activedescendant')).toBe('search-result-1')

    input().dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }))
    flushSync()
    expect(active()).toBe('search-result-0')
  })

  it('opens the active note on Enter', async () => {
    const pushed = vi.spyOn(history, 'pushState')
    render()
    await type('deploy')
    input().dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }))
    input().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    flushSync()
    expect(pushed.mock.calls.at(-1)?.[2]).toBe('/notes/NOTE-1')
    pushed.mockRestore()
  })

  it('inserts an operator when its hint is clicked', async () => {
    render()
    await type('deploy')
    host.querySelector<HTMLButtonElement>('[data-testid="search-hints"] button')!.click()
    flushSync()
    expect(input().value).toBe('deploy path:')
  })
})

describe('the Search switcher button', () => {
  it('is present, pressed when the panel is open, and asks to open it', () => {
    const onsearch = vi.fn()
    mounted.push(
      mount(SidebarChrome, {
        target: host,
        props: { part: 'top', route: { name: 'home' }, searchOpen: true, onsearch },
      }),
    )
    flushSync()
    const button = host.querySelector<HTMLButtonElement>('[data-testid="nav-item-search"]')!
    expect(button.getAttribute('aria-pressed')).toBe('true')
    expect(host.querySelector('[data-testid="nav-item-notes"]')?.getAttribute('aria-current')).toBeNull()
    button.click()
    expect(onsearch).toHaveBeenCalled()
  })
})

describe('the compact search list', () => {
  it('shows the matching lines under a result', () => {
    mounted.push(
      mount(Sidebar, {
        target: host,
        props: { notes: HITS, route: { name: 'home' }, loading: false, query: 'deploy' },
      }),
    )
    flushSync()
    expect(host.querySelectorAll('[data-testid="match-line"]')).toHaveLength(1)
    expect(host.querySelector('mark')?.textContent).toBe('run')
  })

  it('shows no context lines when it is not a search', () => {
    mounted.push(
      mount(Sidebar, {
        target: host,
        props: { notes: HITS, route: { name: 'home' }, loading: false, query: '' },
      }),
    )
    flushSync()
    expect(host.querySelectorAll('[data-testid="match-line"]')).toHaveLength(0)
  })
})
