/**
 * A token's optional narrowing (ADR 0020, KAY-176): which workspaces it may reach, and whether it
 * may reach personal notes. Pure rules for the consent screen and the Tokens list; the enforcement
 * is the backend's, in one place, and a narrowing can only ever *remove* access from the account.
 *
 * Wire shape: `workspace_allow` is `null` for every workspace the account belongs to (today's
 * behaviour, and what every older token has) or a list of ids; `allow_personal` is `false` to hide
 * the personal notes.
 */

export interface Narrowing {
  workspace_allow: number[] | null
  allow_personal: boolean
}

export const UNNARROWED: Narrowing = { workspace_allow: null, allow_personal: true }

/** What the picker holds: `everything` is the radio, `ids`/`personal` the "only these" boxes. */
export interface Selection {
  everything: boolean
  ids: ReadonlySet<number>
  personal: boolean
}

export function selectionOf(narrowing: Narrowing | undefined): Selection {
  if (narrowing === undefined || (narrowing.workspace_allow === null && narrowing.allow_personal)) {
    return { everything: true, ids: new Set(), personal: true }
  }
  return {
    everything: false,
    ids: new Set(narrowing.workspace_allow ?? []),
    personal: narrowing.allow_personal,
  }
}

export function narrowingOf(selection: Selection, available: readonly number[]): Narrowing {
  if (selection.everything) {
    return UNNARROWED
  }
  return {
    // Only ids the account still has: a stale pre-selection must not be sent back.
    workspace_allow: available.filter((id) => selection.ids.has(id)),
    allow_personal: selection.personal,
  }
}

/** A token that would reach nothing at all, which the server refuses with a `422`. */
export function reachesNothing(narrowing: Narrowing): boolean {
  return (
    narrowing.workspace_allow !== null &&
    narrowing.workspace_allow.length === 0 &&
    !narrowing.allow_personal
  )
}

/** A short plain-language line for the Tokens list and the consent summary. */
export function describeNarrowing(
  narrowing: Partial<Narrowing> | undefined,
  names: ReadonlyMap<number, string> = new Map(),
): string {
  const allow = narrowing?.workspace_allow ?? null
  const personal = narrowing?.allow_personal ?? true
  if (allow === null && personal) {
    return 'All notes and workspaces'
  }
  if (allow === null) {
    return 'All workspaces, not personal notes'
  }
  const parts = allow.map((id) => names.get(id) ?? `workspace ${id}`)
  if (personal) {
    parts.unshift('personal notes')
  }
  return `Only ${parts.join(', ')}`
}
