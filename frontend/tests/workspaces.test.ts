/** `lib/workspaces.ts` (KAY-175): the pure rules behind the switcher, the scoped list and the
 *  member screen. No DOM, no network. */
import { describe, expect, it } from 'vitest'

import type { Note } from '../src/lib/types'
import {
  CONTAINER_KEY,
  type Member,
  type Workspace,
  canManage,
  canWrite,
  containerName,
  memberAddBody,
  memberControls,
  readStoredContainer,
  resolveContainer,
  roleIn,
  scopeNotes,
  workspaceNameProblem,
  writeStoredContainer,
} from '../src/lib/workspaces'

const ws = (id: number, role: Workspace['role']): Workspace => ({
  id,
  name: `W${id}`,
  role,
  created_at: '2026-10-01T00:00:00+00:00',
  updated_at: '2026-10-01T00:00:00+00:00',
})

const note = (ref: string, workspace_id: number | null): Note => ({
  ref,
  id: Number(ref.slice(5)),
  title: ref,
  body: '',
  path: '',
  created_at: '',
  updated_at: '',
  workspace_id,
})

const member = (email: string, role: Member['role']): Member => ({
  user_id: `00000000-0000-4000-8000-00000000000${email.length % 10}`,
  email,
  role,
  created_at: '',
})

function memoryStorage(initial: Record<string, string> = {}): Storage {
  const data = new Map(Object.entries(initial))
  return {
    getItem: (key) => data.get(key) ?? null,
    setItem: (key, value) => void data.set(key, value),
    removeItem: (key) => void data.delete(key),
  } as Storage
}

describe('access', () => {
  it('maps the roles onto the READ < WRITE < MANAGE ladder', () => {
    expect([canWrite('viewer'), canWrite('editor'), canWrite('owner'), canWrite(null)]).toEqual([
      false,
      true,
      true,
      false,
    ])
    expect([canManage('viewer'), canManage('editor'), canManage('owner'), canManage(null)]).toEqual([
      false,
      false,
      true,
      false,
    ])
  })

  it('treats the personal space as the caller own, and a workspace they are not in as nothing', () => {
    const list = [ws(1, 'viewer')]
    expect(roleIn(list, null)).toBe('owner')
    expect(roleIn(list, 1)).toBe('viewer')
    expect(roleIn(list, 2)).toBeNull()
  })
})

describe('the container in force', () => {
  const notes = [note('NOTE-1', null), note('NOTE-2', 1), note('NOTE-3', null), note('NOTE-4', 2)]

  it('keeps one container of a mixed list, in order', () => {
    expect(scopeNotes(notes, null).map((n) => n.ref)).toEqual(['NOTE-1', 'NOTE-3'])
    expect(scopeNotes(notes, 1).map((n) => n.ref)).toEqual(['NOTE-2'])
    expect(scopeNotes(notes, 9)).toEqual([])
  })

  it('falls back to personal when the remembered workspace is gone', () => {
    expect(resolveContainer(1, [ws(1, 'editor')])).toBe(1)
    expect(resolveContainer(1, [ws(2, 'editor')])).toBeNull()
    expect(resolveContainer(null, [ws(2, 'editor')])).toBeNull()
  })

  it('names a container', () => {
    expect(containerName([ws(1, 'owner')], null)).toBe('Personal')
    expect(containerName([ws(1, 'owner')], 1)).toBe('W1')
    expect(containerName([], 5)).toBe('Workspace 5')
  })

  it('remembers the choice and never throws on bad storage', () => {
    const storage = memoryStorage()
    expect(readStoredContainer(storage)).toBeNull()
    writeStoredContainer(3, storage)
    expect(readStoredContainer(storage)).toBe(3)
    writeStoredContainer(null, storage)
    expect(storage.getItem(CONTAINER_KEY)).toBeNull()
    expect(readStoredContainer(memoryStorage({ [CONTAINER_KEY]: 'abc' }))).toBeNull()
    expect(readStoredContainer(memoryStorage({ [CONTAINER_KEY]: '-2' }))).toBeNull()
    const broken = {
      getItem: () => {
        throw new Error('blocked')
      },
    } as unknown as Storage
    expect(readStoredContainer(broken)).toBeNull()
  })
})

describe('members', () => {
  it('sends an email or an account id, never both, and nothing else', () => {
    expect(memberAddBody(' a@b.co ', 'editor')).toEqual({ email: 'a@b.co', role: 'editor' })
    const id = '123e4567-e89b-42d3-a456-426614174000'
    expect(memberAddBody(id, 'viewer')).toEqual({ user_id: id, role: 'viewer' })
    expect(memberAddBody('not an email', 'viewer')).toBeNull()
    expect(memberAddBody('', 'viewer')).toBeNull()
  })

  it('validates a workspace name', () => {
    expect(workspaceNameProblem('  ')).not.toBeNull()
    expect(workspaceNameProblem('x'.repeat(101))).not.toBeNull()
    expect(workspaceNameProblem('Team')).toBeNull()
  })

  it('shows member controls only to an owner, and never on the last owner', () => {
    const members = [member('o@x.io', 'owner'), member('e@x.io', 'editor')]
    expect(memberControls('viewer', members[1]!, members).canRemove).toBe(false)
    expect(memberControls('editor', members[1]!, members).canChangeRole).toBe(false)
    expect(memberControls('owner', members[1]!, members)).toMatchObject({
      canChangeRole: true,
      canRemove: true,
    })
    const last = memberControls('owner', members[0]!, members)
    expect(last).toMatchObject({ canChangeRole: false, canRemove: false })
    expect(last.reason).toMatch(/at least one owner/)
    const two = [...members, member('o2@x.io', 'owner')]
    expect(memberControls('owner', two[0]!, two).canRemove).toBe(true)
  })
})
