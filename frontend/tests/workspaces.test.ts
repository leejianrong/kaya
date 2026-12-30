/** `lib/workspaces.ts` (KAY-175): the pure rules behind the switcher, the scoped list and the
 *  member screen. No DOM, no network. */
import { describe, expect, it } from 'vitest'

import {
  CONTAINER_KEY,
  type Member,
  type Workspace,
  canManage,
  canWrite,
  canLeave,
  containerName,
  containerParam,
  moveFailure,
  moveTargets,
  memberAddBody,
  memberControls,
  readStoredContainer,
  resolveContainer,
  roleIn,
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

  it('spells a container as the API does', () => {
    expect(containerParam(null)).toBe('personal')
    expect(containerParam(12)).toBe('12')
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

describe('moving a note between containers', () => {
  it('offers nothing without MANAGE on the source', () => {
    expect(moveTargets([ws(1, 'editor'), ws(2, 'owner')], 1)).toEqual([])
    expect(moveTargets([ws(1, 'viewer')], 1)).toEqual([])
    expect(moveTargets([ws(1, 'owner')], 9)).toEqual([])
  })

  it('lists only destinations with WRITE, never the source', () => {
    const list = [ws(1, 'owner'), ws(2, 'editor'), ws(3, 'viewer')]
    expect(moveTargets(list, null).map((t) => t.container)).toEqual([1, 2])
    expect(moveTargets(list, 1).map((t) => t.container)).toEqual([null, 2])
    expect(moveTargets(list, 1)[0]!.name).toBe('Personal')
  })

  it('says the refusal in words, per code', () => {
    const err = (status: number, code: string) => Object.assign(new Error('raw'), { status, code })
    expect(moveFailure(err(403, 'note_forbidden'), 'Team', 'Docs')).toMatch(/owner of Team/)
    expect(moveFailure(err(403, 'workspace_forbidden'), 'Team', 'Docs')).toMatch(/add notes to Docs/)
    expect(moveFailure(err(404, 'workspace_not_found'), 'Team', 'Docs')).toMatch(/add notes to Docs/)
    expect(moveFailure(err(404, 'note_not_found'), 'Team', 'Docs')).toMatch(/gone/)
    expect(moveFailure(new Error('boom'), 'Team', 'Docs')).toBe('boom')
  })
})

describe('leaving a workspace', () => {
  const me = '00000000-0000-4000-8000-000000000001'
  const row = (id: string, role: Member['role']): Member => ({ user_id: id, email: `${id}@x.io`, role, created_at: '' })

  it('is offered to a non-owner member', () => {
    expect(canLeave([row(me, 'viewer'), row('b', 'owner')], me)).toBe(true)
  })

  it('is absent for the last owner, and present once there are two', () => {
    expect(canLeave([row(me, 'owner'), row('b', 'editor')], me)).toBe(false)
    expect(canLeave([row(me, 'owner'), row('b', 'owner')], me)).toBe(true)
  })

  it('is absent when the account is unknown or not listed', () => {
    expect(canLeave([row('b', 'owner')], me)).toBe(false)
    expect(canLeave([row(me, 'viewer')], null)).toBe(false)
  })

  it('takes Remove off the caller own row but keeps their role select', () => {
    const members = [row(me, 'owner'), row('b', 'owner')]
    expect(memberControls('owner', members[0]!, members, me)).toMatchObject({ canChangeRole: true, canRemove: false })
    expect(memberControls('owner', members[1]!, members, me)).toMatchObject({ canChangeRole: true, canRemove: true })
  })
})
