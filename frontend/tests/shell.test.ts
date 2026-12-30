// @vitest-environment jsdom
/**
 * The component-test harness, established here so KAN-553/554/555/556 do not each add one and
 * produce three lockfile conflicts (KAN-552).
 *
 * The harness is `jsdom` plus Svelte's own `mount`/`unmount` and `flushSync`. No component-testing
 * library: `@testing-library/svelte` would buy queries and cleanup over an API that is already three
 * functions, and `frontend/` has a standing obligation to keep its dependency list short enough that
 * each addition is a decision. If a later card wants better queries, add them then, with a reason.
 *
 * What this file proves: the harness works at all, and the two structural claims this card makes —
 * PLAN §S9's container, and the fact that the KAN-723 package list is gone.
 */

import { type Component, flushSync, mount, unmount } from 'svelte'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from '../src/App.svelte'
import EditorPane from '../src/components/EditorPane.svelte'
import Sidebar from '../src/components/Sidebar.svelte'
import * as auth from '../src/lib/auth'
import type { Note } from '../src/lib/types'
import { editorArrived } from './editor-arrival'
import { box } from './reactive.svelte'
import { FAKE_TOKEN } from './token'

function note(overrides: Partial<Note> = {}): Note {
  return {
    ref: 'NOTE-6',
    id: 6,
    title: 'Weekly review',
    body: '# Week of 2026-08-03\n',
    path: 'journal/2026/08/weekly-review.md',
    created_at: '2026-08-09T10:00:00+00:00',
    updated_at: '2026-08-09T10:00:00.123456+00:00',
    workspace_id: null,
    ...overrides,
  }
}

let host: HTMLDivElement
const mounted: unknown[] = []

function render<Props extends Record<string, unknown>>(
  component: Component<Props, Record<string, unknown>>,
  props: Props,
): HTMLDivElement {
  mounted.push(mount(component, { target: host, props }))
  flushSync()
  return host
}

beforeEach(() => {
  host = document.createElement('div')
  document.body.append(host)
})

afterEach(() => {
  for (const instance of mounted.splice(0)) {
    unmount(instance as never)
  }
  host.remove()
  auth.clearToken()
})

describe('the component harness', () => {
  it('mounts a Svelte 5 component into a jsdom document', () => {
    const target = render(Sidebar, { notes: [note()], route: { name: 'home' }, loading: false })

    expect(target.querySelector('nav')).not.toBeNull()
    expect(target.textContent).toContain('Weekly review')
    expect(target.querySelector('a[href^="/notes/"]')?.getAttribute('href')).toBe('/notes/NOTE-6')
  })

  it('renders a note with an empty path without crashing', () => {
    // Two of the seeded notes have `path: ''`. `path` is mutable metadata and not identity (ADR
    // 0008), so an empty one is a legitimate note and not a broken row.
    const target = render(Sidebar, {
      notes: [note({ ref: 'NOTE-3', title: 'T', path: '' })],
      route: { name: 'note', ref: 'NOTE-3' },
      loading: false,
    })

    expect(target.textContent).toContain('T')
    expect(target.querySelector('a[aria-current="page"]')).not.toBeNull()
  })
})

/**
 * The nodes `EditorPane`'s `$effect` creates — the *only* nodes allowed inside S9's container.
 *
 * **KAN-553 changed this one line** and nothing else in the container guard: the placeholder became
 * `new EditorView({ parent })`, so the selector became `:scope > .cm-editor`. The assertions below
 * are written against "whatever the effect made", so they held across the swap unchanged — including
 * the zero state, because CM6's own `placeholder()` extension renders "No note open." *inside* the
 * view rather than as a Svelte node beside it.
 */
const IMPERATIVE = ':scope > .cm-editor'

/** A node named for a failure message: `text "loading"`, `comment ""`, `<span>`. */
function describeNode(node: Node): string {
  if (node.nodeType === Node.TEXT_NODE) {
    return `text ${JSON.stringify(node.textContent)}`
  }
  if (node.nodeType === Node.COMMENT_NODE) {
    return `comment ${JSON.stringify(node.textContent)} (a Svelte block anchor)`
  }
  return `<${node.nodeName.toLowerCase()}> ${JSON.stringify(node.textContent)}`
}

/**
 * Everything in the container that the `$effect` did not put there.
 *
 * Over **`childNodes`**, not `children`. That distinction is the whole assertion: `children` is an
 * `HTMLCollection` of elements, so it cannot see a text node — and one word of interpolated text is
 * the single most likely way a future author breaks S9. `childNodes` also sees the comment anchor a
 * `{#if}` leaves behind even when the block renders nothing, which is a Svelte-owned node in CM6's
 * subtree that looks like an empty container to any element-wise check.
 */
function foreignNodes(container: Element): string[] {
  const own = new Set<Node>(container.querySelectorAll(IMPERATIVE))
  return Array.from(container.childNodes)
    .filter((node) => !own.has(node))
    .map(describeNode)
}

describe("PLAN §S9's editor container", () => {
  it('holds exactly the nodes its own $effect created, and nothing Svelte made', async () => {
    // An **identity** check, not a property check. The earlier version of this test asked whether
    // each child element carried a Svelte scoping class, which was blind three ways over: a
    // scoping class only exists when a scoped style rule matches the element, `children` never
    // sees text, and neither sees a block anchor. Asking "is this node one the effect made?"
    // replaces all three questions with one that cannot be satisfied accidentally.
    const opened = box<Note | null>(note())
    mounted.push(
      mount(EditorPane, {
        target: host,
        props: {
          get note() {
            return opened.value
          },
          error: null,
        },
      }),
    )
    await editorArrived(host)

    const container = host.querySelector('.editor-host')!

    // Both halves are load-bearing. Without the first, an empty container would pass — and an
    // empty container means the effect never ran, which is a broken editor rather than a clean one.
    expect(container.querySelectorAll(IMPERATIVE)).toHaveLength(1)
    expect(foreignNodes(container)).toEqual([])

    // Across prop states, because a rendered check only ever sees the props it was handed, and a
    // `{#if note}` inside the container would be invisible in whichever state made it false.
    // `tests/editor-container.test.ts` closes that gap properly, over the template source.
    for (const next of [note({ ref: 'NOTE-7', title: 'Architecture notes' }), null, note()]) {
      opened.value = next
      flushSync()
      expect(container.querySelectorAll(IMPERATIVE)).toHaveLength(1)
      expect(foreignNodes(container)).toEqual([])
    }
  })

  it('tears the old contents down when the note changes, rather than stacking them up', async () => {
    // SLICES §V3: "the editor mounts once per note and tears down cleanly on navigation (no leaked
    // listeners)". The `$effect`'s return value is what makes that true, and this is the assertion
    // that notices when it stops being returned — an `EditorView` per visited note, all of them
    // still listening, is a leak that looks like nothing until the app is slow.
    const opened = box<Note | null>(note())
    mounted.push(
      mount(EditorPane, {
        target: host,
        props: {
          get note() {
            return opened.value
          },
          error: null,
        },
      }),
    )
    await editorArrived(host)

    const container = host.querySelector('.editor-host')!
    expect(container.childElementCount).toBe(1)

    opened.value = note({ ref: 'NOTE-7', title: 'Architecture notes' })
    flushSync()
    expect(container.childElementCount).toBe(1)

    opened.value = null
    flushSync()
    expect(container.childElementCount).toBe(1)
    expect(container.textContent).toContain('No note open')
  })

  it('removes the container itself on unmount', async () => {
    const instance = mount(EditorPane, { target: host, props: { note: note(), error: null } })
    await editorArrived(host)
    expect(host.querySelector('.editor-host')).not.toBeNull()

    unmount(instance)
    flushSync()
    expect(host.querySelector('.editor-host')).toBeNull()
  })

  /**
   * **This assertion inverted in KAN-553, and the inversion is the card landing rather than a pin
   * being edited away.**
   *
   * KAN-552 asserted the body renders *outside* the container, because the body was a
   * `<pre>` beside a placeholder and anything in the container was by definition Svelte's. Under a
   * real editor the body *is* the document, and the document lives inside CM6's subtree — so "the
   * body is never inside the container" is now precisely false, and a version of this test that
   * still passed would mean the editor was not holding the note.
   *
   * What S9 actually protects survives the inversion intact, and it is checked in two places that
   * did **not** move: the identity check over `childNodes` above, which says every node in there was
   * made by the `$effect`, and `tests/editor-container.test.ts`, which parses this component and says
   * the container has zero template children. Between them, "the body is inside the container but no
   * Svelte node put it there" is asserted from both directions. So this test's job changed from
   * "the body is outside" to "the body reached the editor and appears nowhere else", which is what
   * the read-only `<pre>` being deleted actually means.
   */
  it("puts the note body in CM6's document and nowhere else in the pane", async () => {
    const target = render(EditorPane, { note: note({ body: 'MARKER-BODY' }), error: null })
    await editorArrived(target)
    const container = target.querySelector('.editor-host')!

    expect(container.querySelector('.cm-content')!.textContent).toContain('MARKER-BODY')

    // Exactly once in the whole pane: the deleted `<pre class="body">` was a second copy of the
    // document sitting next to a live editor of it, which is a rendering of the payload rather than
    // a view of it.
    expect(target.textContent!.split('MARKER-BODY')).toHaveLength(2)
  })
})

describe('the shell', () => {
  it('never leaks a fragment of a set credential into the rendered shell', () => {
    // KAN-1791 deleted the header's own `token set`/`token not set` readout along with "Clear
    // token" — `lib/auth.ts`'s `credentialState()` is still the only thing allowed to describe a
    // credential to a person, and `tests/auth.test.ts` already sweeps everything *it* exposes. What
    // is still this file's job is the same sweep run over the shell's own rendered output, so a
    // future surface that renders the token into a `<p>` (the trap KAN-555 met once already) is
    // still caught here rather than only at the seam.
    auth.setToken(FAKE_TOKEN)
    render(App, {})

    for (let start = 0; start + 4 <= FAKE_TOKEN.length; start += 1) {
      expect(document.body.innerHTML).not.toContain(FAKE_TOKEN.slice(start, start + 4))
    }
  })

  it('shows the landing state instead of the note list when there is no credential', () => {
    // KAN-555 replaced the one honest paragraph this used to assert with the real landing state.
    // What is asserted here is the *shell's* half only — no sidebar, and a landing region present —
    // because everything about the GitHub sign-in button, the pandan link and the `401` recovery
    // lives in `tests/landing.test.ts`. KAN-1791 removed the paste form this used to also check for;
    // there is no credential-typing surface left in the shell at all.
    const target = render(App, {})
    expect(target.querySelector('.landing')).not.toBeNull()
    expect(target.querySelector('[data-testid="github-signin"]')).not.toBeNull()
    expect(target.querySelector('nav')).toBeNull()
  })

  it('carries no hard-coded build-status table (KAN-723)', () => {
    // The page this replaced claimed `kaya-client` and `kaya-cli` do not boot, months after both
    // shipped. It was a second copy of CLAUDE.md's package table, it drifted twice inside one epic,
    // and the false claim reached the built bundle — so the list is deleted, not corrected.
    auth.setToken(FAKE_TOKEN)
    const target = render(App, {})

    expect(target.textContent).not.toContain('the kaya console script')
    expect(target.textContent).not.toContain('the shared core')
    expect(target.textContent).not.toContain('Show every package')
  })
})

/**
 * KAN-1739: `/tokens` is reachable with **no** pasted credential — the one deliberate exception to
 * "everything but the shell needs one" the rest of this file's `authed` assertions establish.
 * `Tokens.svelte`'s own network calls are exercised fully in `tests/tokens-page.test.ts`; what's
 * asserted here is only the routing claim `App.svelte` itself is responsible for.
 */
describe('the /tokens route (KAN-1739)', () => {
  const realFetch = globalThis.fetch
  const realPathname = window.location.pathname

  beforeEach(() => {
    // Answered generically so this describe block is about routing, not about `Tokens.svelte`'s
    // own fetch shapes (already covered in `tests/tokens-page.test.ts`).
    globalThis.fetch = vi.fn(async () =>
      new Response(JSON.stringify({ error: { code: 'unauthorized', message: 'no' } }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      }),
    ) as unknown as typeof fetch
    window.history.pushState({}, '', '/tokens')
  })

  afterEach(() => {
    globalThis.fetch = realFetch
    window.history.pushState({}, '', realPathname)
  })

  it('renders the tokens page instead of the landing state, with no credential set', () => {
    const target = render(App, {})

    expect(target.querySelector('.landing')).toBeNull()
    expect(target.querySelector('[data-testid="paste-form"]')).toBeNull()
    expect(target.textContent).toContain('Tokens')
  })

  it('still renders the tokens page for a visitor who does have a pasted credential', () => {
    auth.setToken(FAKE_TOKEN)
    const target = render(App, {})

    expect(target.querySelector('.landing')).toBeNull()
    expect(target.textContent).toContain('Tokens')
  })

  it('the header no longer carries a Tokens link (KAN-1818: it lives under Settings)', () => {
    const withoutCredential = render(App, {})
    expect(withoutCredential.querySelector('.tokens-link')).toBeNull()
    expect(withoutCredential.querySelector('.topbar a[href="/tokens"]')).toBeNull()
  })
})

/**
 * KAN-1157: the link to pandan, resolved through the same `resolvePandanHref` (KAN-1156)
 * `Landing.svelte` uses. KAN-1818 moved it from the topbar to the Settings page, so these tests
 * open `/settings`; the claims (hidden when unset/unsafe/unreachable, never for a visitor with no
 * credential) are unchanged. The `App` reaches the network
 * through the ambient `fetch` with no injected seam, the same reason `tests/landing.test.ts` stubs
 * `globalThis.fetch` rather than mocking `lib/meta.ts` directly — a mock of the module would not
 * notice a change to the request URL or shape.
 */
describe('the pandan nav link (KAN-1157)', () => {
  const PANDAN = 'https://pandan.example.test'
  const realFetch = globalThis.fetch

  function jsonResponse(status: number, body: unknown): Response {
    return new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    })
  }

  /** Every request this describe block's App instances make, other than `/api/v1/meta`, answered
   * with an empty note list — nothing here is about the sidebar, and an unmocked `/api/v1/notes`
   * would just be a second, unrelated failure logged into `failure`. */
  const realPathname = window.location.pathname

  function stubFetch(meta: () => Response | Promise<Response>): void {
    window.history.pushState({}, '', '/settings/about')
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/v1/meta') {
        return meta()
      }
      if (url === '/api/v1/notes?workspace_id=personal') {
        return jsonResponse(200, { notes: [] })
      }
      return jsonResponse(404, { error: { code: 'not_found', message: `nothing fake at ${url}` } })
    }) as unknown as typeof fetch
  }

  afterEach(() => {
    globalThis.fetch = realFetch
    window.history.pushState({}, '', realPathname)
  })

  /** Poll until `predicate` holds, flushing Svelte between attempts — `resolvePandanHref` resolves
   * over a real (fake) `fetch`, not synchronously, so a bare `flushSync()` after `render` is too
   * early to see its result. */
  async function until(predicate: () => boolean, label: string): Promise<void> {
    for (let turn = 0; turn < 400; turn += 1) {
      flushSync()
      if (predicate()) {
        return
      }
      await new Promise((resolve) => setTimeout(resolve, 5))
    }
    throw new Error(`timed out waiting for ${label}`)
  }

  /** Let a settled promise chain's effects land, then flush — for asserting a *negative* once
   * nothing further is expected to happen (`tests/landing.test.ts`'s `settle()` explains why this
   * needs several macrotask turns rather than one). */
  async function settle(): Promise<void> {
    for (let turn = 0; turn < 12; turn += 1) {
      await new Promise((resolve) => setTimeout(resolve, 0))
      flushSync()
    }
  }

  it('renders once GET /api/v1/meta resolves to a configured pandan, opening in a new tab', async () => {
    stubFetch(() => jsonResponse(200, { pandan_url: PANDAN }))
    auth.setToken(FAKE_TOKEN)
    const target = render(App, {})

    // Absent until the fetch resolves — the whole point of fetching rather than assuming.
    expect(target.querySelector('[data-testid="pandan-link"]')).toBeNull()
    await until(
      () => target.querySelector('[data-testid="pandan-link"]') !== null,
      'the pandan nav link',
    )

    const link = target.querySelector('[data-testid="pandan-link"]')!
    expect(link.getAttribute('href')).toBe(`${PANDAN}/`)
    expect(link.getAttribute('target')).toBe('_blank')
    // Matches `Landing.svelte`'s own pandan link (`tests/landing.test.ts`), rather than the bare
    // `noopener` the card's one-line description names — one convention for one destination.
    expect(link.getAttribute('rel')).toBe('noopener noreferrer')
    expect(link.textContent?.trim()).toMatch(/^pandan/)
  })

  it('is hidden entirely, not shown-and-disabled, when meta resolves to no pandan', async () => {
    // `resolvePandanHref` folds an unset origin and a fetch failure into the same `null` (see
    // `lib/meta.ts`), so one case here stands in for both.
    stubFetch(() => jsonResponse(200, { pandan_url: '' }))
    auth.setToken(FAKE_TOKEN)
    const target = render(App, {})
    await settle()

    expect(target.querySelector('[data-testid="pandan-link"]')).toBeNull()
    // Not merely missing the test id — there is no dead anchor standing in for it either.
    expect(Array.from(target.querySelectorAll('a')).some((a) => a.textContent?.trim() === 'pandan'))
      .toBe(false)
  })

  it('is hidden when GET /api/v1/meta cannot be reached at all', async () => {
    stubFetch(() => {
      throw new TypeError('Failed to fetch')
    })
    auth.setToken(FAKE_TOKEN)
    const target = render(App, {})
    await settle()

    expect(target.querySelector('[data-testid="pandan-link"]')).toBeNull()
  })

  it('never renders for an unauthenticated visitor, even when meta resolves to a pandan', async () => {
    stubFetch(() => jsonResponse(200, { pandan_url: PANDAN }))
    const target = render(App, {})
    await settle()

    expect(target.querySelector('[data-testid="pandan-link"]')).toBeNull()
  })

  it('is hidden, not linked, when meta resolves to an unsafe scheme', async () => {
    // `tests/meta.test.ts` already proves `pandanHref('javascript:…')` returns `null` at the unit
    // level. That is a different claim from this one: this asserts `App.svelte` itself only ever
    // renders the *resolved* `pandanHref` state, never `meta.pandan_url` raw — a template edit that
    // swapped in the unvalidated value (or read the meta response a second, unguarded way) would
    // pass every test above it in this file while putting `javascript:` in a real `href` inside
    // kaya's own origin, which is exactly the mistake `lib/meta.ts`'s `pandanHref` docstring exists
    // to prevent. CLAUDE.md's rule that a structural/unit guard doesn't cover a behavioural claim at
    // a different altitude, turned into a test at the shell.
    stubFetch(() => jsonResponse(200, { pandan_url: 'javascript:alert(1)' }))
    auth.setToken(FAKE_TOKEN)
    const target = render(App, {})
    await settle()

    expect(target.querySelector('[data-testid="pandan-link"]')).toBeNull()
    expect(target.innerHTML).not.toContain('javascript:')
  })

  it('unmounting before GET /api/v1/meta resolves neither throws nor renders a stale link', async () => {
    // The nav-link effect's cleanup (`return () => abort.abort()`, `App.svelte`) fires on unmount
    // before the fetch below ever settles. `resolvePandanHref` folds the resulting `AbortError` into
    // `null` the same as any other failure (`lib/meta.ts`), so the risk here isn't an uncaught
    // rejection — it's the `.then` still running after the component is gone and writing to `$state`
    // nobody will read, which Svelte tolerates silently today. Worth pinning as a known-safe race now
    // that what's gated on it is a real nav link, not sign-in copy nobody could navigate away from
    // mid-fetch.
    let resolveMeta: ((response: Response) => void) | undefined
    stubFetch(
      () =>
        new Promise<Response>((resolve) => {
          resolveMeta = resolve
        }),
    )
    auth.setToken(FAKE_TOKEN)
    const instance = mount(App, { target: host, props: {} })
    flushSync()

    expect(() => {
      unmount(instance)
      flushSync()
    }).not.toThrow()

    // Resolve only after the component is gone — nothing should observe it.
    resolveMeta?.(jsonResponse(200, { pandan_url: PANDAN }))
    await settle()

    expect(host.querySelector('[data-testid="pandan-link"]')).toBeNull()
  })
})

describe('the nav column', () => {
  const realFetch = globalThis.fetch
  const realPathname = window.location.pathname

  function jsonResponse(status: number, body: unknown): Response {
    return new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    })
  }

  /** `/api/v1/meta` and `/users/me` both answered emptily — nothing in this block is about the
   * pandan link or `Tokens.svelte`'s own cookie session, both already covered elsewhere. */
  beforeEach(() => {
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/v1/notes?workspace_id=personal') {
        return jsonResponse(200, { notes: [] })
      }
      if (url === '/api/v1/meta') {
        return jsonResponse(200, { pandan_url: null })
      }
      return jsonResponse(404, { error: { code: 'not_found', message: `nothing fake at ${url}` } })
    }) as unknown as typeof fetch
  })

  afterEach(() => {
    globalThis.fetch = realFetch
    window.history.pushState({}, '', realPathname)
  })

  async function until(predicate: () => boolean, label: string): Promise<void> {
    for (let turn = 0; turn < 400; turn += 1) {
      flushSync()
      if (predicate()) {
        return
      }
      await new Promise((resolve) => setTimeout(resolve, 5))
    }
    throw new Error(`timed out waiting for ${label}`)
  }

  it('is absent with no credential — nothing to switch between beside a sign-in page', () => {
    const target = render(App, {})
    expect(target.querySelector('[data-testid="nav-column"]')).toBeNull()
  })

  it('renders once authenticated, with Notes active on the home route', async () => {
    auth.setToken(FAKE_TOKEN)
    const target = render(App, {})
    await until(() => target.querySelector('[data-testid="nav-column"]') !== null, 'the nav column')

    expect(target.querySelector('[data-testid="nav-item-notes"]')?.getAttribute('aria-current')).toBe(
      'page',
    )
    expect(target.querySelector('[data-testid="nav-item-graph"]')?.getAttribute('aria-current')).toBeNull()
    expect(target.querySelector('[data-testid="nav-item-settings"]')?.getAttribute('aria-current')).toBeNull()
    expect(target.querySelector('[data-testid="nav-item-tokens"]')).toBeNull()
  })

  it('marks Graph active on the /graph route', async () => {
    window.history.pushState({}, '', '/graph')
    auth.setToken(FAKE_TOKEN)
    const target = render(App, {})
    await until(() => target.querySelector('[data-testid="nav-column"]') !== null, 'the nav column')

    expect(target.querySelector('[data-testid="nav-item-graph"]')?.getAttribute('aria-current')).toBe(
      'page',
    )
    expect(target.querySelector('[data-testid="nav-item-notes"]')?.getAttribute('aria-current')).toBeNull()
  })

  it('still renders, with Settings active, on the /tokens route', async () => {
    window.history.pushState({}, '', '/tokens')
    auth.setToken(FAKE_TOKEN)
    const target = render(App, {})
    await until(() => target.querySelector('[data-testid="nav-column"]') !== null, 'the nav column')

    expect(target.querySelector('[data-testid="nav-item-settings"]')?.getAttribute('aria-current')).toBe(
      'page',
    )
    // KAY-188: the same frame as every other Settings page, so the header does not move.
    expect(target.querySelector('.sidebar')).not.toBeNull()
  })

  it('navigates to /graph without a reload when clicked', async () => {
    auth.setToken(FAKE_TOKEN)
    const target = render(App, {})
    await until(() => target.querySelector('[data-testid="nav-column"]') !== null, 'the nav column')

    target.querySelector<HTMLAnchorElement>('[data-testid="nav-item-graph"]')!.click()
    await until(() => window.location.pathname === '/graph', 'the route to change')

    expect(target.querySelector('[data-testid="nav-item-graph"]')?.getAttribute('aria-current')).toBe(
      'page',
    )
  })
})

describe('the mount-time session check (KAN-1791)', () => {
  // Replaces the silent cookie-to-bearer bootstrap PR #178 (`86e6e1a`) added: `apiRequest` now
  // trusts a live `kayaauth` cookie directly for every note-API call (ADR 0012), so there is no
  // longer any need to mint and stash a `kaya_pat_…` bearer just to satisfy a precheck that no
  // longer exists. What is still needed is a way to tell "cookie-only session, reached by reload"
  // apart from "genuinely logged out" — that's `fetchCurrentUser()` (`lib/identity.ts`), asked once.
  const realFetch = globalThis.fetch

  function jsonResponse(status: number, body: unknown): Response {
    return new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    })
  }

  afterEach(() => {
    globalThis.fetch = realFetch
  })

  async function until(predicate: () => boolean, label: string): Promise<void> {
    for (let turn = 0; turn < 400; turn += 1) {
      flushSync()
      if (predicate()) {
        return
      }
      await new Promise((resolve) => setTimeout(resolve, 5))
    }
    throw new Error(`timed out waiting for ${label}`)
  }

  async function settle(): Promise<void> {
    for (let turn = 0; turn < 12; turn += 1) {
      await new Promise((resolve) => setTimeout(resolve, 0))
      flushSync()
    }
  }

  it('reaches the note list from a live cookie session alone, with no bearer ever minted', async () => {
    let tokenPosts = 0
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === '/api/v1/tokens' && method === 'POST') {
        // Must never be reached: minting a bearer is exactly what this fix removes.
        tokenPosts += 1
        return jsonResponse(201, { error: { code: 'should_not_happen', message: 'unexpected' } })
      }
      if (url === '/users/me' && method === 'GET') {
        return jsonResponse(200, { id: 'u1', email: 'jian@example.test' })
      }
      if (url === '/api/v1/notes?workspace_id=personal') {
        return jsonResponse(200, { notes: [note()] })
      }
      if (url === '/api/v1/meta') {
        return jsonResponse(200, { pandan_url: null })
      }
      return jsonResponse(404, { error: { code: 'not_found', message: `nothing fake at ${url}` } })
    }) as unknown as typeof fetch

    expect(auth.credentialState()).toBe('not set')
    const target = render(App, {})

    await until(() => (target.textContent ?? '').includes('Weekly review'), 'the note list')

    // The whole point: the note list is reachable and `sessionStorage` was never touched to get
    // there — a cookie-only session stays cookie-only.
    expect(auth.credentialState()).toBe('not set')
    expect(tokenPosts).toBe(0)
    expect(target.querySelector('.landing')).toBeNull()
    expect(target.querySelector('[data-testid="nav-column"]')).not.toBeNull()
  })

  it('renders directly from an existing bearer, with no /users/me round trip at all', async () => {
    let usersMeCalls = 0
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/users/me') {
        usersMeCalls += 1
        return jsonResponse(200, { id: 'u1', email: 'jian@example.test' })
      }
      if (url === '/api/v1/notes?workspace_id=personal') {
        return jsonResponse(200, { notes: [note()] })
      }
      if (url === '/api/v1/meta') {
        return jsonResponse(200, { pandan_url: null })
      }
      return jsonResponse(404, { error: { code: 'not_found', message: `nothing fake at ${url}` } })
    }) as unknown as typeof fetch

    auth.setToken(FAKE_TOKEN)
    const target = render(App, {})

    await until(() => (target.textContent ?? '').includes('Weekly review'), 'the note list')
    await settle()

    // A bearer already in the tab is a known-good signal on its own — asking `/users/me` about it
    // too would be a redundant round trip on every single page load.
    expect(usersMeCalls).toBe(0)
  })

  it('stays on the landing state when there is no live cookie session either', async () => {
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/users/me') {
        return jsonResponse(401, { error: { code: 'unauthorized', message: 'not signed in' } })
      }
      return jsonResponse(404, { error: { code: 'not_found', message: `nothing fake at ${url}` } })
    }) as unknown as typeof fetch

    const target = render(App, {})
    await settle()

    expect(auth.credentialState()).toBe('not set')
    expect(target.querySelector('.landing')).not.toBeNull()
  })

  it('asks /users/me exactly once per mount, even once a later 401 flips `authed` back', async () => {
    // The guard this test pins: an effect keyed on `authed` alone would refire the moment a real
    // `401` (`discard()`, `App.svelte`) flips it back to `false`, and a rerun at that exact moment
    // would re-ask a session check that has nothing to do with the request that just failed.
    let usersMeCalls = 0
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/users/me') {
        usersMeCalls += 1
        return jsonResponse(200, { id: 'u1', email: 'jian@example.test' })
      }
      if (url === '/api/v1/notes?workspace_id=personal') {
        return jsonResponse(401, { error: { code: 'invalid_token', message: 'no longer valid' } })
      }
      if (url === '/api/v1/meta') {
        return jsonResponse(200, { pandan_url: null })
      }
      return jsonResponse(404, { error: { code: 'not_found', message: `nothing fake at ${url}` } })
    }) as unknown as typeof fetch

    const target = render(App, {})
    // The cookie session check succeeds (authed flips true), then the note list's own request comes
    // back 401 and `discard()` flips it straight back to false.
    await until(() => target.querySelector('.landing') !== null, 'the landing state to return')

    expect(usersMeCalls).toBe(1)
    await settle()
    expect(usersMeCalls).toBe(1)
  })
})
