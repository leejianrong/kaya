/**
 * Workspaces in the SPA (ADR 0017, KAY-175): the wire shapes, the calls, and the pure rules the
 * switcher, the note list and the member screen decide with. Components only consume these.
 *
 * A **container** is where a note lives: `null` is the caller's personal space, a number is a
 * workspace id. The tree the SPA draws is one container at a time (ADR 0017 §Paths and folders).
 *
 * **The server filters.** `GET /notes`, `/notes/trash` and `/graph` take `workspace_id=<id>|personal`
 * ({@link containerParam}); there is no client-side narrowing of a mixed list.
 *
 * Roles are the wire's (`viewer`, `editor`, `owner`); the access ladder they map to is ADR 0017's
 * `READ < WRITE < MANAGE`. The server enforces it, so everything here only decides what to *show*.
 */

import { apiRequest, type RequestOptions } from './api'

export type Role = 'viewer' | 'editor' | 'owner'
export type Container = number | null

export const ROLES: readonly Role[] = ['viewer', 'editor', 'owner']

export interface Workspace {
  id: number
  name: string
  /** The caller's own role in it. */
  role: Role
  created_at: string
  updated_at: string
}

export interface Member {
  user_id: string
  email: string
  role: Role
  created_at: string
}

type Options = Pick<RequestOptions, 'signal' | 'fetchImpl'>

export function listWorkspaces(options: Options = {}): Promise<Workspace[]> {
  return apiRequest<Workspace[]>('workspaces', options)
}

export function createWorkspace(name: string, options: Options = {}): Promise<Workspace> {
  return apiRequest<Workspace>('workspaces', { ...options, method: 'POST', body: { name } })
}

export function renameWorkspace(id: number, name: string, options: Options = {}): Promise<Workspace> {
  return apiRequest<Workspace>(`workspaces/${id}`, { ...options, method: 'PATCH', body: { name } })
}

/** `409 workspace_not_empty` when it still holds notes; the API's message says so. */
export async function deleteWorkspace(id: number, options: Options = {}): Promise<void> {
  await apiRequest<null>(`workspaces/${id}`, { ...options, method: 'DELETE' })
}

/** `GET /me`: the caller's account id and email, so a member screen can tell which row is theirs. */
export interface Me {
  user_id: string
  email: string
}

export function fetchMe(options: Options = {}): Promise<Me> {
  return apiRequest<Me>('me', options)
}

export function listMembers(id: number, options: Options = {}): Promise<Member[]> {
  return apiRequest<Member[]>(`workspaces/${id}/members`, options)
}

export function addMember(id: number, body: MemberAddBody, options: Options = {}): Promise<Member> {
  return apiRequest<Member>(`workspaces/${id}/members`, { ...options, method: 'POST', body })
}

export function changeMemberRole(
  id: number,
  userId: string,
  role: Role,
  options: Options = {},
): Promise<Member> {
  return apiRequest<Member>(`workspaces/${id}/members/${encodeURIComponent(userId)}`, {
    ...options,
    method: 'PATCH',
    body: { role },
  })
}

export async function removeMember(id: number, userId: string, options: Options = {}): Promise<void> {
  await apiRequest<null>(`workspaces/${id}/members/${encodeURIComponent(userId)}`, {
    ...options,
    method: 'DELETE',
  })
}

// ---- access ---------------------------------------------------------------------------------

/** `viewer` reads, `editor` also writes, `owner` also manages. */
const RANK: Record<Role, number> = { viewer: 0, editor: 1, owner: 2 }

/** The caller's role in a container. Personal space is always the caller's own (`owner`); a
 *  workspace the caller is not in (not listed yet, or just left) is `null`: no access. */
export function roleIn(workspaces: readonly Workspace[], container: Container): Role | null {
  if (container === null) {
    return 'owner'
  }
  return workspaces.find((workspace) => workspace.id === container)?.role ?? null
}

/** WRITE: create, edit, move and delete notes. Hides every edit affordance when `false`. */
export function canWrite(role: Role | null): boolean {
  return role !== null && RANK[role] >= RANK.editor
}

/** MANAGE: rename or delete the workspace and manage its members. */
export function canManage(role: Role | null): boolean {
  return role !== null && RANK[role] >= RANK.owner
}

const LABELS: Record<Role, string> = { viewer: 'Viewer', editor: 'Editor', owner: 'Owner' }
const BLURBS: Record<Role, string> = {
  viewer: 'can read',
  editor: 'can read and edit notes',
  owner: 'can also manage members',
}

export function roleLabel(role: Role): string {
  return LABELS[role]
}

export function roleBlurb(role: Role): string {
  return BLURBS[role]
}

export function isRole(value: unknown): value is Role {
  return value === 'viewer' || value === 'editor' || value === 'owner'
}

// ---- the container in force ---------------------------------------------------------------------

/** The `workspace_id` query value for a container: `personal` or the id (the API's own spelling). */
export function containerParam(container: Container): string {
  return container === null ? 'personal' : String(container)
}

/** The remembered container if the caller still belongs to it, else personal. */
export function resolveContainer(stored: Container, workspaces: readonly Workspace[]): Container {
  return stored !== null && workspaces.some((workspace) => workspace.id === stored) ? stored : null
}

export function containerName(workspaces: readonly Workspace[], container: Container): string {
  if (container === null) {
    return 'Personal'
  }
  return workspaces.find((workspace) => workspace.id === container)?.name ?? `Workspace ${container}`
}

export const CONTAINER_KEY = 'kaya.container'

function defaultStorage(): Storage | null {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
}

/** Never throws. Anything but a positive integer is personal. */
export function readStoredContainer(storage: Storage | null = defaultStorage()): Container {
  try {
    const value = Number(storage?.getItem(CONTAINER_KEY))
    return Number.isInteger(value) && value > 0 ? value : null
  } catch {
    return null
  }
}

export function writeStoredContainer(
  container: Container,
  storage: Storage | null = defaultStorage(),
): void {
  try {
    if (container === null) {
      storage?.removeItem(CONTAINER_KEY)
    } else {
      storage?.setItem(CONTAINER_KEY, String(container))
    }
  } catch {
    // Not remembered; the choice still applies this session.
  }
}

// ---- members ------------------------------------------------------------------------------------

export interface MemberAddBody {
  user_id?: string
  email?: string
  role: Role
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

/** What the "add member" box typed becomes: an email or an account id, never both. `null` for
 *  something that is neither, so the form can say so instead of sending a doomed request. */
export function memberAddBody(input: string, role: Role): MemberAddBody | null {
  const text = input.trim()
  if (UUID.test(text)) {
    return { user_id: text, role }
  }
  if (/^[^\s@]+@[^\s@]+$/.test(text)) {
    return { email: text, role }
  }
  return null
}

/** `null` when fine, else why not. The server trims and bounds it too. */
export function workspaceNameProblem(name: string): string | null {
  const text = name.trim()
  if (text === '') {
    return 'Give the workspace a name.'
  }
  if (text.length > 100) {
    return 'That name is too long (100 characters at most).'
  }
  return null
}

export interface MemberControls {
  /** The role select is live. */
  canChangeRole: boolean
  canRemove: boolean
  /** Why a control is off, for the title and the screen reader; `null` when none is. */
  reason: string | null
}

const LAST_OWNER =
  'A workspace keeps at least one owner. Make someone else an owner first.'

/**
 * What the caller may do to one row. Only an owner manages members; and the last owner can be
 * neither demoted nor removed (the server answers `409 last_owner`, but a button that cannot work
 * should not look like it can). The caller's own row has no Remove: leaving is {@link canLeave}'s
 * own button, so "remove me" is never two controls. `meId` is `null` until `GET /me` answers.
 */
export function memberControls(
  callerRole: Role | null,
  member: Member,
  members: readonly Member[],
  meId: string | null = null,
): MemberControls {
  if (!canManage(callerRole)) {
    return { canChangeRole: false, canRemove: false, reason: null }
  }
  const owners = members.filter((found) => found.role === 'owner').length
  if (member.role === 'owner' && owners <= 1) {
    return { canChangeRole: false, canRemove: false, reason: LAST_OWNER }
  }
  return { canChangeRole: true, canRemove: member.user_id !== meId, reason: null }
}

/** Whether to offer "Leave workspace": the caller is in the list and is not its last owner. */
export function canLeave(members: readonly Member[], meId: string | null): boolean {
  const mine = members.find((member) => member.user_id === meId)
  if (mine === undefined) {
    return false
  }
  return mine.role !== 'owner' || members.filter((found) => found.role === 'owner').length > 1
}

// ---- moving a note between containers --------------------------------------------------------------

export interface MoveTarget {
  container: Container
  name: string
}

/**
 * The containers a note in `source` can be moved to (ADR 0017 amendment): MANAGE on the source and
 * WRITE on the destination, else none, so the menu item is absent rather than failing.
 */
export function moveTargets(workspaces: readonly Workspace[], source: Container): MoveTarget[] {
  if (!canManage(roleIn(workspaces, source))) {
    return []
  }
  const all: Container[] = [null, ...workspaces.map((workspace) => workspace.id)]
  return all
    .filter((container) => container !== source && canWrite(roleIn(workspaces, container)))
    .map((container) => ({ container, name: containerName(workspaces, container) }))
}

/** The sentence the confirm dialog opens with. */
export function moveSummary(title: string, from: string, to: string): string {
  return `Move "${title}" from ${from} to ${to}.`
}

export const MOVE_WARNING =
  'This changes who can see it; links to and from it are re-resolved in the new container.'

/** A refusal in words for the dialog; `error` is whatever the call threw. */
export function moveFailure(error: unknown, from: string, to: string): string {
  const code = (error as { code?: unknown } | null)?.code
  const status = (error as { status?: unknown } | null)?.status
  if (code === 'note_forbidden') {
    return `You need to be an owner of ${from} to move a note out of it.`
  }
  if (code === 'workspace_forbidden' || code === 'workspace_not_found') {
    return `You cannot add notes to ${to}. It may have changed since you opened this page.`
  }
  if (status === 404) {
    return 'That note is gone (deleted, or no longer visible to you).'
  }
  return error instanceof Error ? error.message : 'Could not move the note.'
}
