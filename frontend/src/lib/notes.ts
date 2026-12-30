/**
 * The five note calls, one function each, and nothing else.
 *
 * This module holds no state and makes no decisions about what a caller sees — it is the typed
 * surface of `/api/v1/notes` and the place a component looks instead of assembling a path. Every
 * function returns a **complete record** (see `api.ts` on ADR 0004); none of them filters fields,
 * cuts prose or counts anything.
 */

import { apiRequest, type RequestOptions } from './api'
import type {
  Link,
  LinkList,
  Note,
  NoteCreate,
  NoteList,
  NoteUpdate,
  NoteVersion,
  NoteVersionList,
  TrashList,
  TrashedNote,
} from './types'
import { containerParam, type Container } from './workspaces'

type Options = Pick<RequestOptions, 'signal' | 'fetchImpl'>

/**
 * The path for one note, with the ref as a **single** percent-encoded segment.
 *
 * `encodeURIComponent` rather than `encodeURI`, and shared by every ref-taking call for the same
 * reason `kaya-client` shares `_note_path`: a ref is one segment, so a `/` inside a bad ref must
 * become `%2F` and address a 404 rather than silently becoming a different route. `#NOTE-12` is a
 * documented `400` from the backend (ADR 0008), and it only gets there if the `#` survives the trip
 * — unencoded it would be a fragment the request never carries.
 */
export function notePath(ref: string): string {
  return `notes/${encodeURIComponent(ref)}`
}

/** The API's largest page (`backend/app/api/paging.py`'s `MAX_LIMIT`). */
const PAGE_SIZE = 200

/**
 * Every note the caller owns, newest first — or, with `q`, the ones that match it (KAN-559).
 *
 * `q` is forwarded to `GET /api/v1/notes?q=` exactly as it arrived: `undefined` adds no query
 * parameter at all, which is the same request this function always made, and a defined value is
 * sent verbatim, blank or not. `app/api/search.py` is the one place that decides what a blank `q`
 * means — a present-but-empty term is a `400 empty_search_query` — and this module has no second
 * opinion to disagree with it. **Whether to send `q` at all for an empty search box is one branch
 * the caller makes**, not this function: a cleared box must send no `q`, never `q=`.
 *
 * The response is the same `NoteList` shape a plain list gets, so this stays one function rather
 * than a second one for the search case.
 *
 * **Paged since KAY-140.** The API returns one page and a `next_cursor`; the sidebar and the search
 * list need every note, so this follows the cursor to the end (continuation pages are `PAGE_SIZE`).
 * Pass `firstPageOnly` for just the first, best-ranked page (the wikilink autocomplete does).
 * `workspace` narrows it to one container on the server: `null` is the personal space.
 */
export async function listNotes(
  options: Options & { q?: string; firstPageOnly?: boolean; workspace?: Container } = {},
): Promise<Note[]> {
  const { q, firstPageOnly, workspace, ...rest } = options
  const notes: Note[] = []
  let cursor: string | null = null
  do {
    // The first request is the plain one this function always made (the server's page of 50); only
    // a continuation asks for the largest page, so a big corpus is a few requests.
    const parts = q === undefined ? [] : [`q=${encodeURIComponent(q)}`]
    // KAY-175: one container (`workspace_id=personal|<id>`); omitted, the server returns every one
    // the caller can read. A cursor is bound to its filter, so every page repeats it.
    if (workspace !== undefined) {
      parts.push(`workspace_id=${containerParam(workspace)}`)
    }
    if (cursor !== null) {
      parts.push(`limit=${PAGE_SIZE}`, `cursor=${encodeURIComponent(cursor)}`)
    }
    const payload: NoteList = await apiRequest<NoteList>(
      parts.length === 0 ? 'notes' : `notes?${parts.join('&')}`,
      rest,
    )
    notes.push(...payload.notes)
    cursor = firstPageOnly === true ? null : (payload.next_cursor ?? null)
  } while (cursor !== null)
  return notes
}

/** One note, addressed as `NOTE-12`, `note-12` or `12` — all three resolve identically. */
export function getNote(ref: string, options: Options = {}): Promise<Note> {
  return apiRequest<Note>(notePath(ref), options)
}

export function createNote(input: NoteCreate, options: Options = {}): Promise<Note> {
  return apiRequest<Note>('notes', { ...options, method: 'POST', body: input })
}

/**
 * Change `title`, `body` and/or `path`. Omitted fields are left alone.
 *
 * Pass `if_updated_at` and the write is guarded: a stale value is a `409` carrying both versions
 * (`ApiError.details`), and nothing is written. Omit it and the write is a plain overwrite, **by
 * specification** — so there is no `force` parameter here, exactly as `kaya note edit` has no
 * `--force`. The unguarded write is spelled by not passing something.
 */
export function updateNote(ref: string, patch: NoteUpdate, options: Options = {}): Promise<Note> {
  return apiRequest<Note>(notePath(ref), { ...options, method: 'PATCH', body: patch })
}

/**
 * Move a note between folders. Sugar over {@link updateNote}, and it must stay sugar.
 *
 * ADR 0008: moving a note *is* a `PATCH` to `path`, with no link rewriting and no move endpoint.
 * It takes no precondition because ADR 0009 guards only writes touching `body`, so one here would
 * be accepted and ignored — a parameter that silently does nothing is worse than one that does not
 * exist.
 */
export function moveNote(ref: string, path: string, options: Options = {}): Promise<Note> {
  return updateNote(ref, { path }, options)
}

/**
 * Move a note to another container (ADR 0017 amendment, KAY-175): `null` is the personal space.
 * Sugar over {@link updateNote} carrying the explicit `workspace_id`; the ref and `path` stay.
 */
export function moveNoteToContainer(ref: string, to: Container, options: Options = {}): Promise<Note> {
  return updateNote(ref, { workspace_id: to }, options)
}

/**
 * Move or rename a folder: `POST /api/v1/notes/move-folder` (KAN-2000, ADR 0008 amendment). The
 * server rewrites the leading path prefix `from` to `to` on every note of the caller's under it, in
 * one transaction, and answers how many it changed. A bad name is a `422 invalid_folder_move` whose
 * message is written for a person.
 */
export async function moveFolder(
  from: string,
  to: string,
  options: Options = {},
  workspaceId: number | null = null,
): Promise<{ moved: number }> {
  return apiRequest<{ moved: number }>('notes/move-folder', {
    ...options,
    method: 'POST',
    // A folder belongs to a container (ADR 0017): omitted is the personal space.
    body: workspaceId === null ? { from, to } : { from, to, workspace_id: workspaceId },
  })
}

/**
 * Every note of the caller's whose body links to this one — `GET /notes/{ref}/backlinks` (KAN-568).
 *
 * **It returns `Note[]` because the API returns the same `NoteList` a plain list does**, so this is
 * `listNotes` at a different URL and there is no second type, no second envelope and no `Backlink`
 * interface anywhere in `frontend/`. `backend/app/api/links.py` argues that end of it: a backlink
 * *is* a note, and a link-shaped record would publish a second spelling of something the caller can
 * already read. `kaya-client` reached the same conclusion from the other side — its `backlinks()`
 * returns the note noun and the note columns, so `--fields` and `--full` arrived with no code
 * written for them.
 *
 * Two properties worth knowing before building on it, both `app.auth.notes_linking_to`'s rather than
 * this function's:
 *
 * - **It makes no upstream call.** "Which notes mention this one" is a join over two of kaya's own
 *   tables, so this request is answerable with pandan stopped and a cold cache (ADR 0003, SLICES
 *   §V5's R5.1). Every other read in this module needs pandan for authentication and this one does
 *   too — what it does not need is pandan for its *content*, which `/links` does.
 * - **The match key is `resolved_id`, never the title**, so renaming a note does not break the
 *   backlinks to it, and an edge whose `resolved_id` is still `NULL` is deliberately not a backlink
 *   to anything.
 *
 * Order is `updated_at DESC, id DESC` — the list order and not a relevance one, because nothing was
 * searched for. Nothing here re-sorts it.
 *
 * The ref goes through `notePath`, so it is one percent-encoded segment exactly as it is for every
 * other ref-taking call, and the suffix is appended outside the encoding.
 */
export async function listBacklinks(ref: string, options: Options = {}): Promise<Note[]> {
  const payload = await apiRequest<NoteList>(`${notePath(ref)}/backlinks`, options)
  return payload.notes
}

/**
 * The notes the caller may read that cite a Pandan card or epic, `GET /mentions/{target}`
 * (KAY-217, ADR 0021). A note collection like {@link listBacklinks}, answered without pandan.
 * `target` is one encoded path segment; the API decides what is a card ref.
 */
export async function listMentions(target: string, options: Options = {}): Promise<Note[]> {
  const payload = await apiRequest<NoteList>(`mentions/${encodeURIComponent(target)}`, options)
  return payload.notes
}

/**
 * Every wikilink this note's body currently contains, resolved as far as `/links` managed —
 * `GET /notes/{ref}/links` (KAN-566), read by KAN-567's editor pill.
 *
 * Unlike {@link listBacklinks}, this one is **not** the note noun: `/links` answers with `LinkRead`
 * rows, because a pill needs `target_kind`/`target_ref`/`resolved_ref`/`title`/`column` and a note
 * record has none of the first two. So `lib/types.ts` gained a `Link` interface for this call alone.
 *
 * May reach pandan for the pandan-shaped rows (`backend/app/api/links.py`) and never fails for that
 * reason — an unreachable pandan degrades every pandan-kind row to unresolved rather than refusing
 * the request (ADR 0003, Q26). A note-to-note edge never depends on pandan at all.
 */
export async function listLinks(ref: string, options: Options = {}): Promise<Link[]> {
  const payload = await apiRequest<LinkList>(`${notePath(ref)}/links`, options)
  return payload.links
}

/**
 * Every version of this note's body, newest first — `GET /notes/{ref}/versions` (R13/KAN-1064),
 * read by KAN-1065's History tab.
 *
 * **Full records, same as everything else this module returns.** The backend's design call
 * (`backend/app/api/schemas.py`'s `NoteVersionRead`) is that a version's whole `body` rides along
 * in the list response — a note body is small prose, and a preview is a selection over rows
 * already in hand, not a second request. `restoreVersion` below is what turns that selection into
 * a write.
 */
export async function listVersions(ref: string, options: Options = {}): Promise<NoteVersion[]> {
  const payload = await apiRequest<NoteVersionList>(`${notePath(ref)}/versions`, options)
  return payload.versions
}

/**
 * Restore a version: sugar over {@link updateNote}, and it must stay sugar (ADR 0008's `moveNote`
 * is the precedent — a restore is not a route, it is a `PATCH` whose `body` came from history).
 *
 * `ifUpdatedAt` is **required** here, unlike `updateNote`'s own optional precondition: a restore
 * is a write a person did not just type, aimed from a rail beside the editor rather than from
 * inside it, and BREADBOARD.md's R13 is explicit that it "goes through the same 409 precondition
 * as any other edit" — the caller (`HistoryPanel.svelte`) always has the open note's `updated_at`
 * in hand, so there is no honest reason for this one call site to spell the unguarded write.
 */
export function restoreVersion(
  ref: string,
  body: string,
  ifUpdatedAt: string,
  options: Options = {},
): Promise<Note> {
  return updateNote(ref, { body, if_updated_at: ifUpdatedAt }, options)
}

/**
 * Every trashed note, newest-trashed first (KAY-139), following the cursor like `listNotes`.
 * The first request is the plain one; continuations ask for the largest page.
 */
export async function listTrash(
  options: Options & { workspace?: Container } = {},
): Promise<TrashedNote[]> {
  const { workspace, ...rest } = options
  const notes: TrashedNote[] = []
  let cursor: string | null = null
  do {
    const parts = workspace === undefined ? [] : [`workspace_id=${containerParam(workspace)}`]
    if (cursor !== null) {
      parts.push(`limit=${PAGE_SIZE}`, `cursor=${encodeURIComponent(cursor)}`)
    }
    const query: string = parts.length === 0 ? '' : `?${parts.join('&')}`
    const payload: TrashList = await apiRequest<TrashList>(`notes/trash${query}`, rest)
    notes.push(...payload.notes)
    cursor = payload.next_cursor ?? null
  } while (cursor !== null)
  return notes
}

/** Take a note out of the trash, as it was (same ref, body, `updated_at`, links, history). */
export function restoreNote(ref: string, options: Options = {}): Promise<Note> {
  return apiRequest<Note>(`${notePath(ref)}/restore`, { ...options, method: 'POST' })
}

/** Permanently delete a trashed note. `204`; a note that is not in the trash is a `409`. */
export async function purgeNote(ref: string, options: Options = {}): Promise<void> {
  await apiRequest<null>(`${notePath(ref)}/purge`, { ...options, method: 'DELETE' })
}

/** Move the note to the trash (KAY-139: `DELETE` no longer removes it). `204`, no body. */
export async function deleteNote(ref: string, options: Options = {}): Promise<void> {
  await apiRequest<null>(notePath(ref), { ...options, method: 'DELETE' })
}
