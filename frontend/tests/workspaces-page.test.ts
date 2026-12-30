// @vitest-environment jsdom
/**
 * `Workspaces.svelte` (KAY-175): create, the member list per role, and the owner-only controls,
 * against a stubbed `fetch`. The role decides what is *present*, not what is disabled.
 */
import { flushSync, mount, unmount } from 'svelte'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import Workspaces from '../src/components/Workspaces.svelte'
import WorkspaceSwitcher from '../src/components/WorkspaceSwitcher.svelte'
import * as auth from '../src/lib/auth'
import type { Workspace } from '../src/lib/workspaces'
import { FAKE_TOKEN } from './token'

let host: HTMLDivElement
const mounted: unknown[] = []
const realFetch = globalThis.fetch
let calls: Array<{ url: string; method: string; body: unknown }>
let memberRows: unknown[]
let respond: (url: string, method: string, body: unknown) => Response | null

const json = (status: number, body: unknown): Response =>
  new Response(body === null ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })

const ws = (id: number, role: Workspace['role'], name = `Team ${id}`): Workspace => ({
  id,
  name,
  role,
  created_at: '',
  updated_at: '',
})

const OWNER = { user_id: '00000000-0000-4000-8000-000000000001', email: 'o@x.io', role: 'owner', created_at: '' }
const EDITOR = { user_id: '00000000-0000-4000-8000-000000000002', email: 'e@x.io', role: 'editor', created_at: '' }

beforeEach(() => {
  host = document.createElement('div')
  document.body.append(host)
  auth.setToken(FAKE_TOKEN)
  calls = []
  memberRows = [OWNER, EDITOR]
  respond = () => null
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method ?? 'GET'
    const body = init?.body ? JSON.parse(init.body as string) : undefined
    calls.push({ url, method, body })
    const custom = respond(url, method, body)
    if (custom !== null) {
      return custom
    }
    if (url === '/api/v1/me') {
      return json(200, { user_id: OWNER.user_id, email: OWNER.email })
    }
    if (/\/workspaces\/\d+\/members$/.test(url) && method === 'GET') {
      return json(200, memberRows)
    }
    return json(404, { error: { code: 'not_found', message: `nothing fake at ${url}` } })
  }) as unknown as typeof fetch
})

afterEach(() => {
  for (const instance of mounted.splice(0)) {
    unmount(instance as never)
  }
  host.remove()
  globalThis.fetch = realFetch
  auth.clearToken()
})

const flush = async (): Promise<void> => {
  await new Promise((resolve) => setTimeout(resolve, 0))
  flushSync()
}

function render(workspaces: Workspace[], onchange = vi.fn()) {
  mounted.push(mount(Workspaces, { target: host, props: { workspaces, onchange, onexpired: vi.fn() } }))
  flushSync()
  return onchange
}

const q = <T extends Element>(testid: string): T | null => host.querySelector<T>(`[data-testid="${testid}"]`)

async function openFirst(): Promise<void> {
  q<HTMLButtonElement>('workspace-row')!.click()
  await flush()
}

describe('the member screen by role', () => {
  it('gives an owner every control', async () => {
    render([ws(1, 'owner')])
    await openFirst()
    expect(host.querySelectorAll('[data-testid="member-row"]')).toHaveLength(2)
    expect(q('member-add-form')).not.toBeNull()
    expect(q('workspace-delete')).not.toBeNull()
    expect(q('workspace-rename-form')).not.toBeNull()
    expect(host.querySelectorAll('[data-testid="member-role-select"]')).toHaveLength(1)
    expect(host.querySelectorAll('[data-testid="member-remove"]')).toHaveLength(1)
  })

  it.each(['viewer', 'editor'] as const)('gives a %s the list and nothing to change', async (role) => {
    render([ws(1, role)])
    await openFirst()
    expect(host.querySelectorAll('[data-testid="member-row"]')).toHaveLength(2)
    expect(q('member-add-form')).toBeNull()
    expect(q('workspace-delete')).toBeNull()
    expect(q('workspace-rename-form')).toBeNull()
    expect(q('member-role-select')).toBeNull()
    expect(q('member-remove')).toBeNull()
    expect(q('members-readonly')).not.toBeNull()
  })
})

describe('writes', () => {
  it('creates a workspace and reports it', async () => {
    respond = (url, method) =>
      url === '/api/v1/workspaces' && method === 'POST' ? json(201, ws(7, 'owner', 'Fresh')) : null
    const onchange = render([])
    expect(q('workspaces-empty')).not.toBeNull()
    const input = q<HTMLInputElement>('workspace-name-input')!
    input.value = '  Fresh '
    input.dispatchEvent(new Event('input', { bubbles: true }))
    q<HTMLFormElement>('workspace-create-form')!.requestSubmit()
    await flush()
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ name: 'Fresh' })
    expect(onchange).toHaveBeenCalled()
  })

  it('refuses an empty name without a request', async () => {
    render([])
    q<HTMLFormElement>('workspace-create-form')!.requestSubmit()
    await flush()
    expect(calls.filter((c) => c.url !== '/api/v1/me')).toHaveLength(0)
    expect(q('problem')).not.toBeNull()
  })

  it('adds a member by email with the chosen role', async () => {
    respond = (url, method) =>
      url === '/api/v1/workspaces/1/members' && method === 'POST'
        ? json(201, { ...EDITOR, email: 'n@x.io', role: 'editor' })
        : null
    render([ws(1, 'owner')])
    await openFirst()
    const input = q<HTMLInputElement>('member-add-input')!
    input.value = 'n@x.io'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    const role = q<HTMLSelectElement>('member-add-role')!
    role.value = 'editor'
    role.dispatchEvent(new Event('change', { bubbles: true }))
    q<HTMLFormElement>('member-add-form')!.requestSubmit()
    await flush()
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ email: 'n@x.io', role: 'editor' })
  })

  it('shows the API reason when an add is refused', async () => {
    respond = (url, method) =>
      method === 'POST' && url.endsWith('/members')
        ? json(404, { error: { code: 'account_not_found', message: 'account not found' } })
        : null
    render([ws(1, 'owner')])
    await openFirst()
    const input = q<HTMLInputElement>('member-add-input')!
    input.value = 'ghost@x.io'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    q<HTMLFormElement>('member-add-form')!.requestSubmit()
    await flush()
    expect(q('member-problem')?.textContent).toContain('account not found')
  })

  it('changes a role with a PATCH to that member', async () => {
    respond = (_url, method) => (method === 'PATCH' ? json(200, { ...EDITOR, role: 'viewer' }) : null)
    render([ws(1, 'owner')])
    await openFirst()
    const select = q<HTMLSelectElement>('member-role-select')!
    select.value = 'viewer'
    select.dispatchEvent(new Event('change', { bubbles: true }))
    await flush()
    const patch = calls.find((c) => c.method === 'PATCH')!
    expect(patch.url).toBe(`/api/v1/workspaces/1/members/${EDITOR.user_id}`)
    expect(patch.body).toEqual({ role: 'viewer' })
  })

  it('removes a member', async () => {
    respond = (_url, method) => (method === 'DELETE' ? json(204, null) : null)
    render([ws(1, 'owner')])
    await openFirst()
    q<HTMLButtonElement>('member-remove')!.click()
    await flush()
    expect(calls.find((c) => c.method === 'DELETE')?.url).toBe(`/api/v1/workspaces/1/members/${EDITOR.user_id}`)
  })

  it('deletes a workspace only on the second click, and says why when it is not empty', async () => {
    respond = (_url, method) =>
      method === 'DELETE'
        ? json(409, { error: { code: 'workspace_not_empty', message: 'a workspace that still holds notes cannot be deleted' } })
        : null
    render([ws(1, 'owner')])
    await openFirst()
    q<HTMLButtonElement>('workspace-delete')!.click()
    await flush()
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false)
    q<HTMLButtonElement>('workspace-delete')!.click()
    await flush()
    expect(calls.filter((c) => c.method === 'DELETE')).toHaveLength(1)
    expect(q('member-problem')?.textContent).toContain('still holds notes')
  })
})

describe('the switcher', () => {
  it('renders nothing for an account with no workspace', () => {
    mounted.push(mount(WorkspaceSwitcher, { target: host, props: { workspaces: [], container: null, onswitch: () => true } }))
    flushSync()
    expect(q('workspace-switcher')).toBeNull()
  })

  it('lists personal then each workspace with its role, and reports a choice', () => {
    const onswitch = vi.fn(() => true)
    mounted.push(
      mount(WorkspaceSwitcher, {
        target: host,
        props: { workspaces: [ws(1, 'viewer'), ws(2, 'owner')], container: null, onswitch },
      }),
    )
    flushSync()
    const select = host.querySelector('select')!
    expect([...select.options].map((o) => o.textContent)).toEqual([
      'Personal',
      'Team 1 (viewer)',
      'Team 2 (owner)',
    ])
    select.value = '2'
    select.dispatchEvent(new Event('change', { bubbles: true }))
    expect(onswitch).toHaveBeenCalledWith(2)
  })

  it('puts the select back when the switch is refused', () => {
    mounted.push(
      mount(WorkspaceSwitcher, {
        target: host,
        props: { workspaces: [ws(1, 'viewer')], container: null, onswitch: () => false },
      }),
    )
    flushSync()
    const select = host.querySelector('select')!
    select.value = '1'
    select.dispatchEvent(new Event('change', { bubbles: true }))
    expect(select.value).toBe('personal')
  })
})

describe('you and leaving (KAY-175)', () => {
  it('marks your own row and gives it no Remove', async () => {
    render([ws(1, 'owner')])
    await openFirst()
    const rows = [...host.querySelectorAll('[data-testid="member-row"]')]
    expect(rows[0]!.querySelector('[data-testid="member-you"]')).not.toBeNull()
    expect(rows[1]!.querySelector('[data-testid="member-you"]')).toBeNull()
    expect(rows[0]!.querySelector('[data-testid="member-remove"]')).toBeNull()
  })

  it('hides Leave from the last owner', async () => {
    render([ws(1, 'owner')])
    await openFirst()
    expect(q('workspace-leave')).toBeNull()
  })

  it('lets an editor leave, then reports the workspace gone', async () => {
    // The caller (OWNER's id from /me) is an editor here; someone else owns it.
    memberRows = [{ ...OWNER, user_id: '00000000-0000-4000-8000-000000000009', email: 'x@x.io' }, { ...EDITOR, user_id: OWNER.user_id, email: OWNER.email }]
    respond = (_url, method) => (method === 'DELETE' ? json(204, null) : null)
    const onchange = render([ws(1, 'editor')])
    await openFirst()
    q<HTMLButtonElement>('workspace-leave')!.click()
    await flush()
    const del = calls.find((c) => c.method === 'DELETE')
    expect(del?.url).toBe(`/api/v1/workspaces/1/members/${OWNER.user_id}`)
    expect(onchange).toHaveBeenCalledWith(1)
  })

  it('lets an owner leave when another owner remains', async () => {
    memberRows = [OWNER, { ...EDITOR, role: 'owner' }]
    render([ws(1, 'owner')])
    await openFirst()
    expect(q('workspace-leave')).not.toBeNull()
  })

  it('reports your own role change so the rest of the app follows', async () => {
    memberRows = [OWNER, { ...EDITOR, role: 'owner' }]
    respond = (_url, method) => (method === 'PATCH' ? json(200, { ...OWNER, role: 'editor' }) : null)
    const onchange = render([ws(1, 'owner')])
    await openFirst()
    const select = host.querySelector<HTMLSelectElement>('[data-testid="member-role-select"]')!
    select.value = 'editor'
    select.dispatchEvent(new Event('change', { bubbles: true }))
    await flush()
    expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ role: 'editor' })
    expect(onchange).toHaveBeenCalled()
  })
})
