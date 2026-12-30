<script lang="ts">
  import { tick, untrack } from 'svelte'

  import DeviceApproval from './components/DeviceApproval.svelte'
  import EditorPane from './components/EditorPane.svelte'
  import EditorToolbar from './components/EditorToolbar.svelte'
  import GraphView from './components/GraphView.svelte'
  import Landing from './components/Landing.svelte'
  import Logo from './components/Logo.svelte'
  import ModeSwitch from './components/ModeSwitch.svelte'
  import NavColumn from './components/NavColumn.svelte'
  import PandanConnect from './components/PandanConnect.svelte'
  import PreviewPane from './components/PreviewPane.svelte'
  import BottomSheet from './components/BottomSheet.svelte'
  import Resizer from './components/Resizer.svelte'
  import RightRail from './components/RightRail.svelte'
  import Sidebar from './components/Sidebar.svelte'
  import Settings from './components/Settings.svelte'
  import SettingsLayout from './components/SettingsLayout.svelte'
  import TrashView from './components/TrashView.svelte'
  import Tokens from './components/Tokens.svelte'
  import WorkspaceSwitcher from './components/WorkspaceSwitcher.svelte'
  import MoveNoteDialog from './components/MoveNoteDialog.svelte'
  import Workspaces from './components/Workspaces.svelte'
  import { ApiError } from './lib/api'
  import { clearToken, credentialState } from './lib/auth'
  import { fetchCurrentUser } from './lib/identity'
  import {
    createNote,
    getNote,
    listBacklinks,
    listNotes,
    moveFolder,
    moveNoteToContainer,
    updateNote,
  } from './lib/notes'
  import { folderOf, newNoteDraft } from './lib/newNote'
  import { type Outcome, movePath, pathSegments, renameFolderPrefix } from './lib/tree'
  import { readFullWidthReading, readingMeasure, watchFullWidthReading } from './lib/preferences'
  import NavIcon from './components/NavIcon.svelte'
  import {
    currentRoute,
    interceptClick,
    navigate,
    onNavigate,
    routeHref,
    setNavigationGuard,
    type Route,
  } from './lib/router'
  import {
    modeAvailable,
    noteColumnWidth,
    readStoredMode,
    resolveMode,
    writeStoredMode,
    type NoteMode,
  } from './lib/noteMode'
  import {
    clampWidth,
    effectiveLeft,
    effectiveRight,
    LEFT_WIDTH,
    leftMax,
    RIGHT_WIDTH,
    rightMax,
  } from './lib/panels'
  import {
    panelsResizable,
    readStoredPaneOpen,
    readStoredPanels,
    resolvePaneOpen,
    shellRegions,
    supportingResizable,
    writeStoredPaneOpen,
    writeStoredPanels,
  } from './lib/shell'
import { type EditorCommands, toolbarShown } from './lib/toolbar'
import { watchViewport } from './lib/viewport'
  import type { Note } from './lib/types'
  import {
    type Container,
    type Workspace,
    canWrite,
    containerName,
    moveFailure,
    moveTargets,
    listWorkspaces,
    readStoredContainer,
    resolveContainer,
    roleIn,
    writeStoredContainer,
  } from './lib/workspaces'
  import { currentWindowClass, watchWindowClass, type WindowClass } from './lib/windowClass'
  import { desktopChrome } from './lib/desktopChrome'
  import { isSearchShortcut } from './lib/search'
  import PaneHeader from './components/PaneHeader.svelte'
  import SearchPanel from './components/SearchPanel.svelte'
  import SidebarChrome from './components/SidebarChrome.svelte'
  import DrawerFooter from './components/DrawerFooter.svelte'
  import { drawerOpenOnRoute, swipeClosesDrawer } from './lib/drawer'
  import StatusBar from './components/StatusBar.svelte'

  /**
   * The shell: three regions, the route, and the two reads the regions need. Nothing else.
   *
   * What this file is *not* allowed to become is the place the app's logic accumulates. Three cards
   * run after KAN-552 and each replaces exactly one file — KAN-553 `EditorPane.svelte`, KAN-554
   * `Sidebar.svelte`, KAN-555 `Landing.svelte` — which only works if the regions own their own
   * behaviour and this file owns the layout and the route.
   *
   * KAN-555 kept to that with one exception it had to make here: the *credential lifecycle*. The
   * landing state cannot own it, because acquiring a credential changes which region renders, and
   * losing one is discovered by a `401` on a request the landing state never made. So `authed`,
   * `accept()` and `discard()` live in this file. **KAN-1791 removed the one thing `Landing.svelte`
   * used to do with a credential** — the paste form that called `setToken` and then `accept()` — so
   * `Landing.svelte` now holds no token at all; GitHub sign-in is a full-page redirect, and `authed`
   * flips because the mount-time session check below finds the fresh cookie, never because
   * `Landing.svelte` told it to. `Tokens.svelte`'s "Use this token now" is the one place left that
   * still calls `setToken` and then this file's `accept()`.
   *
   * KAN-1818 made the shell responsive. Which regions render is `lib/shell.ts`'s pure
   * `shellRegions(windowClass, route, authed)`; the grid that places them is this file's CSS, keyed
   * to the same breakpoints (`lib/windowClass.ts`). Compact (<600px) shows the note with the list
   * as a drawer over it (KAY-209, `lib/drawer.ts`), no bottom bar; the header lost its Tokens and pandan
   * links, which live under Settings now.
   *
   * KAN-568 added the **fourth** region, and it is a deliberate exception to the sentence above
   * rather than a drift past it. `BacklinksPanel` could have been a third column of `.split`, and
   * that placement is the one thing this file gets to decide: it would make the rail a sibling of
   * `{#if shownMode !== 'edit'}`, so a toggle about the editor's preview would be one edit away from
   * reflowing or discarding a panel that is about neither pane. KAN-554 and KAN-962 both paid for
   * that rule. Outside `main` the mode switch cannot reach the rail at all, which is the
   * structural version of the property rather than the carefully-placed one — and the rail is not a
   * pane of the document, so it does not want one of `.split`'s `minmax(0, 1fr)` tracks either.
   *
   * There is deliberately no build-status table here. KAN-723: the one this replaced hard-coded
   * `done: false` against `kaya-client` and `kaya-cli`, both of which shipped in V2a/V2b, and the
   * false claim reached the built bundle. It was a second copy of CLAUDE.md's package table and it
   * drifted twice inside one epic, so the fix was to delete the list rather than correct the flags.
   *
   * KAN-1739 added `route.name === 'tokens'` as a **peer of the whole `authed`/`Landing` branch**,
   * not a case nested inside it — the one deliberate exception to "everything but the shell needs a
   * credential" that `authed` otherwise enforces. `Tokens.svelte` reaches kaya's own cookie-session
   * identity (`lib/identity.ts`, ADR 0012), which is a wholly different credential from the one
   * `authed` tracks, and minting your first `kaya_pat_…` cannot itself require a credential already
   * present in the tab. It owns its own session check entirely; this file only routes to it
   * and hands it the same `accept` callback `Landing` gets, so a freshly minted token can flip
   * `authed` and leave `/tokens` without a second credential ever passing through this file.
   *
   * KAN-1743's `route.name === 'device'` is the same exception for the same reason — `verification_
   * uri_complete` is very plausibly the *first* URL a fresh machine's browser ever opens for kaya,
   * so `DeviceApproval.svelte` reaches the identical cookie-session seam `Tokens.svelte` does, and
   * must be reachable with no `authed` bearer in this tab at all.
   */

  let route: Route = $state(currentRoute())
  /**
   * The notes of the one container in force (KAY-175, ADR 0017), as the server filtered them
   * (`workspace_id=`). Writes patch this array; everything that draws or reasons about "the tree"
   * reads it.
   */
  let notes: Note[] = $state([])
  /** The caller's workspaces (with their role in each), and the container whose notes are shown:
   *  `null` is the personal space. Remembered across visits (`lib/workspaces.ts`). */
  let workspaces: Workspace[] = $state([])
  /** Whether the first read of `workspaces` has settled (either way). */
  let workspacesLoaded = $state(false)
  let container: Container = $state(readStoredContainer())
  /** The caller's role in the container, hence whether the list offers create, move and rename. */
  const containerRole = $derived(roleIn(workspaces, container))
  const containerWritable = $derived(canWrite(containerRole))
  let note: Note | null = $state(null)
  const workspaceOf = (found: Note | null): Container => found?.workspace_id ?? null
  /** READ on the open note: it is in a workspace where the caller is a viewer. */
  const noteReadonly = $derived(!canWrite(roleIn(workspaces, workspaceOf(note))))
  const noteWorkspaceName = $derived(
    workspaceOf(note) === null ? null : containerName(workspaces, workspaceOf(note)),
  )
  let listing = $state(true)
  let failure: string | null = $state(null)

  /**
   * KAN-559: the **committed** search term, `''` for "list everything". Owned here, not in
   * `Sidebar`, because it drives the fetch below and `Sidebar` is presentation over the notes it is
   * handed — the same split `notes`/`listing` already make. `Sidebar`'s own `draft` state is the
   * text not yet submitted; this is what the last submit actually asked for.
   */
  let query = $state('')

  /** `Sidebar`'s `onsearch`: commit the trimmed term, which is what re-runs the fetch below. */
  function search(term: string): void {
    query = term
  }

  /**
   * The folder a new note lands in (KAY-166), `''` for none: the folder of the note most recently
   * opened, or of the folder row most recently clicked, whichever came last. Set from the fetched
   * `note` rather than the list, so a deep link whose list has not loaded yet still resolves, and it
   * survives going back to the list on compact, where no note is open.
   */
  let contextFolder = $state('')

  /** `Sidebar`'s `onfolder`: the clicked folder is the current one. */
  function folderClicked(key: string): void {
    contextFolder = key
  }

  $effect(() => {
    if (note !== null) {
      contextFolder = folderOf(note.path)
    }
  })

  /**
   * KAY-168: client-only empty folders (ADR 0008 amendment: a folder exists only because a note is
   * saved beneath it). Held here, not in `Sidebar`, so they survive the list unmounting on compact;
   * never persisted, so a reload drops them. Pruned as soon as a real note lands under one.
   */
  let placeholders: string[] = $state([])

  $effect(() => {
    const live = placeholders.filter(
      (folder) => !notes.some((found) => renameFolderPrefix(found.path, folder, folder) !== null),
    )
    if (live.length !== placeholders.length) {
      placeholders = live
    }
  })

  /** The open note, brought in line with a title/path/stamp the tree just wrote (body untouched, so
   *  a body with unsaved edits is never replaced). `EditorPane` adopts the new fields. */
  function syncOpenNote(stored: Note): void {
    if (note !== null && note.ref === stored.ref) {
      note = { ...note, title: stored.title, path: stored.path, updated_at: stored.updated_at }
    }
  }

  /** An error as an {@link Outcome}; a `401` still goes to `discard()` like every other call. */
  function failed(error: unknown): Outcome {
    if (error instanceof ApiError && error.isUnauthenticated) {
      discard(error.message)
      return { ok: false, message: '' }
    }
    return { ok: false, message: describe(error) }
  }

  /** `Sidebar`'s move (drag, or Move to...): one `PATCH` to `path`, the same as `kaya note move`. */
  async function moveNoteTo(target: Note, folder: string): Promise<Outcome> {
    const path = movePath(target, folder)
    if (path === target.path) {
      return { ok: true, message: `"${target.title}" is already there.` }
    }
    try {
      const stored = await updateNote(target.ref, { path })
      const index = notes.findIndex((found) => found.ref === stored.ref)
      if (index !== -1) {
        notes[index] = stored
      }
      syncOpenNote(stored)
      return {
        ok: true,
        message: `Moved "${stored.title}" to ${folder === '' ? 'the top level' : folder}.`,
      }
    } catch (error) {
      return failed(error)
    }
  }

  /** `Sidebar`'s note rename: the title only, the filename stays separate. */
  async function renameNoteTitle(target: Note, title: string): Promise<Outcome> {
    try {
      const stored = await updateNote(target.ref, { title })
      const index = notes.findIndex((found) => found.ref === stored.ref)
      if (index !== -1) {
        notes[index] = stored
      }
      syncOpenNote(stored)
      return { ok: true, message: `Renamed to "${stored.title}".` }
    } catch (error) {
      return failed(error)
    }
  }

  /**
   * `Sidebar`'s folder rename: `POST /notes/move-folder`, then a re-list (the server restamped every
   * moved note, and this is the one place the list is re-read rather than patched). A folder with no
   * real notes under it is a placeholder and is renamed locally. The open note keeps its ref, so the
   * route does not change (ADR 0008).
   */
  async function renameFolderTo(from: string, to: string): Promise<Outcome> {
    try {
      const hasNotes = notes.some((found) => renameFolderPrefix(found.path, from, to) !== null)
      let moved = 0
      if (hasNotes) {
        moved = (await moveFolder(from, to, {}, container)).moved
        notes = await listNotes({ workspace: container })
        if (note !== null) {
          const fresh = notes.find((found) => found.ref === note?.ref)
          if (fresh !== undefined) {
            syncOpenNote(fresh)
          }
        }
      }
      placeholders = placeholders.map((folder) => renameFolderPrefix(folder, from, to, false) ?? folder)
      return { ok: true, message: hasNotes ? `Renamed folder (${moved} note${moved === 1 ? '' : 's'}).` : 'Renamed folder.' }
    } catch (error) {
      return failed(error)
    }
  }

  /** `Sidebar`'s new folder: a placeholder only, nothing is sent to the server. */
  function addPlaceholder(folder: string): void {
    if (pathSegments(folder).length > 0 && !placeholders.includes(folder)) {
      placeholders = [...placeholders, folder]
    }
  }

  /** The ref whose title field should take focus once it renders (KAY-166), until `EditorPane` says
   *  it has. Separate from `justCreatedRef`, which the mode resolution consumes. */
  let focusTitleRef: string | null = $state(null)

  /** A create already in flight: a second press would pick the same `Untitled` before the first lands. */
  let creatingNote = false

  /**
   * `Sidebar`'s `oncreate` (KAY-166, replacing KAN-1040's inline prompt): create `Untitled` (or
   * `Untitled 1`...) in the current folder at once, open it in Edit with the title focused.
   *
   * Nothing is added to the list before the server answers, so a `401` (existing `discard()` path)
   * or a validation/network failure leaves no phantom row. An active search is cleared: the new note
   * is rarely a match, and a tree that hides the row you just made reads as a failed create.
   *
   * The unsaved-changes question (KAN-969) is asked first, before anything is created.
   */
  async function createAndOpen(folder?: string): Promise<void> {
    if (creatingNote) {
      return
    }
    // Ask about unsaved edits *before* creating: a vetoed navigation after the fact would leave an
    // empty `Untitled` behind for a click the person then cancelled. Answered once, so `navigate()`
    // below does not ask a second time.
    if (!confirmNavigation()) {
      return
    }
    const wasDirty = editorDirty
    editorDirty = false
    creatingNote = true
    try {
      const draft = newNoteDraft(notes, folder ?? contextFolder)
      let created: Note
      try {
        created = await createNote(container === null ? draft : { ...draft, workspace_id: container })
      } catch (error) {
        editorDirty = wasDirty // nothing was created; the unsaved edits are still here to protect
        throw error
      }
      justCreatedRef = created.ref
      focusTitleRef = created.ref
      notes = [created, ...notes.filter((found) => found.ref !== created.ref)]
      query = ''
      navigate(routeHref({ name: 'note', ref: created.ref }))
      notes = await listNotes({ workspace: container })
    } catch (error) {
      absorb(error)
    } finally {
      creatingNote = false
    }
  }

  /**
   * `EditorPane`'s `ondeleted` (KAN-1041, BREADBOARD.md A2): the note is already gone server-side by
   * the time this fires, so `notes` drops it by filtering rather than by a re-fetch — the same reason
   * `discard()` clears state directly instead of re-asking a server that would just say "not found".
   *
   * `editorDirty` is cleared before navigating so `confirmNavigation` does not ask whether to discard
   * unsaved changes to a note that, by the time the question would be asked, no longer exists to save
   * them to — the two-click Delete already was the deliberate act this guard exists to gate.
   */
  /**
   * `TrashView`'s `onrestored` (KAY-139): the note is live again, so the list is re-read (it holds
   * the whole corpus, and the restored note belongs in it) and the note is opened.
   */
  async function trashRestored(ref: string): Promise<void> {
    navigate(routeHref({ name: 'note', ref }))
    try {
      notes = await listNotes({ workspace: container })
    } catch (error) {
      absorb(error)
    }
  }

  function noteDeleted(ref: string): void {
    notes = notes.filter((found) => found.ref !== ref)
    editorDirty = false
    navigate('/')
  }

  /**
   * `EditorPane`'s `onupdated` (KAN-1042/1043, BREADBOARD.md A3/A4): a title- or path-only `PATCH`
   * succeeded, so the matching row in `notes` is replaced with the fresh record.
   *
   * `notes` and the open `note` come from two separate fetches (`listNotes` vs. `getNote`), so the
   * row in `notes` is a *different object* from the one `EditorPane` just edited — there is nothing
   * to mutate in place, only to replace. Assigning `notes[index]` rather than reassigning the whole
   * array is what lets `Sidebar`'s existing subscription (and its tree grouping) pick up the move
   * with no new wiring there.
   */
  function noteUpdated(stored: Note): void {
    const index = notes.findIndex((found) => found.ref === stored.ref)
    if (index !== -1) {
      notes[index] = stored
    }
  }

  /**
   * `RightRail`'s `onrestored` (R13/KAN-1066): a History-tab restore succeeded, so both the sidebar
   * row **and** the open note are replaced with the fresh record.
   *
   * **Not the same as {@link noteUpdated}, and the difference is deliberate.** A title/path-only
   * save never changes what `EditorPane` is already showing — it typed the new title itself — so
   * `noteUpdated` only touches `notes`. A restore changes `body`, and the editor did not type it:
   * the restored text exists only in the History tab's preview and in the response this callback
   * receives. Reassigning `note` here is what pushes it into the editor, because `note` is the one
   * prop `EditorPane`'s own effect watches for an *external* body change — `needsRemount` (`lib/
   * editor.ts`) depends only on the ref, so this does not remount the view; it dispatches the new
   * text as a transaction, the identical path a stale-precondition "keep theirs" already uses.
   */
  function noteRestored(stored: Note): void {
    noteUpdated(stored)
    if (note?.ref === stored.ref) {
      note = stored
    }
  }

  /**
   * Whether this tab has a credential — **reactive**, and KAN-555 is why.
   *
   * It was a `const` read once at mount, which was honest while there was no way to acquire a
   * credential without reloading. Now there is: `Tokens.svelte`'s "Use this token now" calls
   * `accept()` below and the effects re-run off this rune, so a freshly minted bearer reaches the
   * note list without a reload — and GitHub sign-in reaches it too, through the mount-time session
   * check just below rather than through `accept()` at all. It also runs backwards, which is the
   * half that matters more — `discard()` puts the app back in the landing state the moment the API
   * says the credential is no good.
   */
  let authed = $state(credentialState() === 'set')

  /**
   * The one-time mount check for a cookie-only session (ADR 0012's two credential types — a bearer
   * and a `kayaauth` cookie — this file only ever needs to ask about the second one, and only once).
   *
   * `apiRequest` (`lib/api.ts`) now trusts a live cookie session for every note-API call directly, so
   * a tab that has no bearer at all is no longer necessarily a logged-out tab — it might be a reload
   * of a browser that signed in with GitHub and never minted a bearer at all. `authed`'s own initializer
   * above already covers the *other* case for free: a bearer already in `sessionStorage` is a
   * known-good signal, so `authed` starts `true` synchronously and this effect's body below never
   * needs to run for that tab. What is left is the cookie-only tab, and `fetchCurrentUser()` (`lib/
   * identity.ts`) is the one call that can tell it apart from a genuinely logged-out one — it hits
   * the cookie-authenticated `GET /users/me` and resolves to a `CurrentUser` or `null`, never
   * throwing for the logged-out case, the same shape `Tokens.svelte`'s own mount check already uses.
   *
   * **Never mints or stores anything.** The bootstrap this replaced (KAN-1739/PR #178) had to call
   * `POST /api/v1/tokens` and stash the result in `sessionStorage`, because `apiRequest` back then
   * could not yet trust the cookie on its own — that call site was the actual bug this rewrite fixes:
   * it manufactured a second, forgotten credential every time this effect ran, and "Clear token" only
   * ever cleared *that* one. This effect only ever reads; a cookie-only session stays cookie-only for
   * the rest of the tab's life, and every later note-API call keeps authenticating off the cookie.
   *
   * **Guarded to run exactly once per mount, for the same reason the bootstrap it replaced guarded
   * itself.** An effect that reads `authed` and sometimes writes it back would refire the instant
   * `authed` changes for *any* reason — including a later `401` (`discard()`, below) — and a rerun at
   * that moment would be exactly backwards: it would immediately re-ask `/users/me` about a session
   * that request just said doesn't work. `checkedSessionOnMount` starting `true` whenever a bearer is
   * already present (mirroring `authed`'s own initializer) is what keeps that first fast-path tab from
   * ever running this effect's body at all, now or after a later discard.
   */
  let checkedSessionOnMount = credentialState() === 'set'

  $effect(() => {
    if (authed || checkedSessionOnMount) {
      return
    }
    checkedSessionOnMount = true
    fetchCurrentUser()
      .then((user) => {
        if (user !== null) {
          authed = true
        }
      })
      .catch(() => {
        // No live cookie session either — genuinely logged out. Landing is already what renders for
        // `!authed`; there is nothing further to do or report.
      })
  })

  /** The API's own words for why the last credential was refused. Shown by the landing state. */
  let rejected: string | null = $state(null)

  /**
   * How the open note is shown: Read, Edit or Split (KAN-1819; it replaced KAN-554's header Preview
   * toggle). Which modes exist and what a note opens in is `lib/noteMode.ts`; this is the state.
   *
   * **`EditorPane` is deliberately outside every `{#if}` the mode controls, and that placement is the
   * whole of the switch's correctness.** Inside one, the editor would be a *different component
   * instance* every time the mode changed — `$effect` cleanup, `view.destroy()`, a fresh
   * `EditorState` — so choosing Read would throw away your unsaved edit and your undo history on a
   * command that is about how the note is *shown*. The mode reaches the pane only as the `mode`
   * prop, which the template reads and the mount effect does not; Read hides the editor with CSS
   * rather than removing it, so the live document keeps flowing and the preview shows unsaved text.
   * `tests/preview.test.ts` and `tests/note-mode-switch.test.ts` assert the same `EditorView` object
   * survives every switch, holding the same text.
   *
   * Resolved when the open note changes (remembered choice for this size class, else the default —
   * and a note just made through New note opens in Edit below expanded), and written back, per class,
   * only when the *person* picks a mode.
   */
  let mode: NoteMode = $state(
    resolveMode({
      windowClass: currentWindowClass(),
      stored: readStoredMode(currentWindowClass()),
      justCreated: false,
    }),
  )

  /** The ref `createAndOpen` just made, until the first resolution that sees it consumes it. */
  let justCreatedRef: string | null = null

  function chooseMode(next: NoteMode): void {
    mode = next
    writeStoredMode(windowClass, next)
  }

  /**
   * The document the editor is showing right now, out of `EditorPane`'s `ondocument` seam.
   *
   * **A rune of its own, deliberately not written back into `note`.** That separation is what keeps a
   * keystroke from reaching the `$effect` that owns the `EditorView`: `note` is the editor's *input*,
   * and only the fetch below and `discard()` ever assign it, so the identity guard and the
   * `appliedBody` guard in `EditorPane.svelte` never see a content change they have to reason about.
   * Writing the live document into `note.body` here is the plausible-looking mistake — it would not
   * remount (`needsRemount` takes no body parameter, and it must keep taking none) but it would put a
   * per-keystroke round trip through this file between CM6 and itself, with only the echo guard
   * standing between that and PLAN §Open risks' update loop.
   *
   * `publishDocument` is a **named function declaration** rather than an inline arrow, so its identity
   * is stable across every update this component makes. `EditorPane` reads the prop through `untrack`
   * and therefore does not depend on that; handing a component a fresh closure per keystroke is still
   * a bad habit whether or not the callee defends against it.
   */
  let liveDocument = $state('')

  function publishDocument(document: string): void {
    liveDocument = document
  }

  /**
   * Whether the open note's editor holds content the last save does not — `EditorPane`'s own
   * `dirty`, republished through its `ondirty` seam (KAN-969).
   *
   * **Its own rune, deliberately not folded into `note`,** for the identical reason `liveDocument`
   * above is not: `note` is the editor's *input*, and the only things that may ever assign it are the
   * note fetch further down and `discard()`. Writing a per-keystroke-derived flag into it would put
   * exactly the round trip through this file that `liveDocument`'s docstring already refuses, and for
   * the same reason — it would give `EditorPane`'s own identity guard something to reason about that
   * it must never see.
   */
  let editorDirty = $state(false)

  function noteDirty(value: boolean): void {
    editorDirty = value
  }

  /**
   * The one thing {@link setNavigationGuard} asks before a same-tab navigation moves: is there
   * unsaved editor content, and if so, does the person actually want to lose it.
   *
   * **A native `confirm()`, not a component.** Both would say the same one sentence — there is no
   * diff to show here, unlike `ConflictBanner`'s two whole notes, so the comparison that justifies a
   * bespoke component there does not carry over. Building one anyway would need a second piece of
   * app-wide state (the "pending navigation" a custom dialog has to hold while it waits for a click),
   * which is exactly what `router.ts`'s guard slot was designed to let this file avoid owning.
   * `confirm()` is also **synchronous**, which is what lets `interceptClick`'s existing
   * `preventDefault()`-then-`navigate()` shape stay exactly as it is: an async confirmation would have
   * to hold that decision open across a promise, with nothing stopping a second click (or the back
   * button) from landing while the first is still waiting on an answer.
   *
   * `globalThis.confirm` rather than a bare `confirm`, matching `router.ts`'s own convention for
   * anything that might not exist in an environment running this code — and failing **open** (let the
   * navigation through) rather than closed if it somehow is not there, the same direction
   * `globalThis.history` and `globalThis.location` already fail in that file. A test environment with
   * no `confirm` should not be a test environment that can never navigate.
   */
  function confirmNavigation(): boolean {
    if (!editorDirty) {
      return true
    }
    return globalThis.confirm?.('This note has unsaved changes. Leave without saving?') ?? true
  }

  /**
   * Register the navigation guard for as long as this shell is mounted, and hand it back on the way
   * out. `App.svelte` is mounted for the app's whole lifetime in practice, but a test mounts and
   * unmounts many instances in one process, and `router.ts`'s guard slot is module-level state shared
   * by all of them — leaving a previous instance's guard registered would have one test's `confirm()`
   * answer a different test's click.
   */
  $effect(() => {
    setNavigationGuard(confirmNavigation)
    return () => setNavigationGuard(null)
  })

  /**
   * The window size class (KAN-1818), kept live from `matchMedia`. `expanded` where there is none,
   * so every non-browser test sees the original four-region layout.
   */
  let windowClass: WindowClass = $state(currentWindowClass())

  $effect(() => watchWindowClass((next) => (windowClass = next)))

  const regions = $derived(shellRegions(windowClass, route, authed))
  const compact = $derived(windowClass === 'compact')
  /** KAY-197: the expanded layout with no topbar or nav column (see `lib/desktopChrome.ts`). */
  const desktop = $derived(desktopChrome(windowClass, route, authed))

  /** The open note's ref, or `null` — a derived so the effect below re-runs on a *different* note,
   *  never on a re-assignment of the same route. */
  const openRef = $derived(route.name === 'note' ? route.ref : null)

  $effect(() => {
    const ref = openRef
    if (ref === null) {
      return
    }
    const fresh = ref === justCreatedRef
    justCreatedRef = null
    // `windowClass` is read untracked: a resize must not re-pick the mode under someone who is
    // typing. The one resize rule (Split falls back to Edit) is `shownMode`'s, below.
    const current = untrack(() => windowClass)
    mode = resolveMode({ windowClass: current, stored: readStoredMode(current), justCreated: fresh })
  })

  /**
   * KAN-1827: the backlinks/history surface. `regions.supporting` (`lib/shell.ts`) says which kind
   * this window class gets; this file owns the open/closed state and nothing else.
   *
   * - **sheet** (compact): never remembered, closed on every navigation (a tapped backlink lands on
   *   the other note with the sheet gone) and when the window leaves compact.
   * - **pane** (medium, expanded): closed by default so the document keeps the width, and the
   *   person's choice is remembered per window class in `localStorage` (`lib/shell.ts`).
   *
   * The rail is in the grid only while the pane is open, so a grid column and its content always
   * agree (a column with no rail would be a stripe of empty page).
   */
  const supporting = $derived(regions.supporting)
  let sheetOpen = $state(false)

  /**
   * KAY-209: the phone's left drawer (`lib/drawer.ts`). The list stays mounted (so a search, the
   * expanded folders and the scroll position survive closing it); closed, it is off-screen and
   * `inert`. Open while the drawer is up, the note, the phone bar and everything else behind the
   * scrim are `inert` too, which is the focus trap.
   */
  let drawerOpen = $derived(drawerOpenOnRoute(route))
  let drawerToggle: HTMLElement | null = $state(null)
  let drawerEl: HTMLElement | null = $state(null)
  let swipe: { x: number; y: number } | null = null

  function openDrawer(): void {
    drawerOpen = true
    // After the flush: the drawer is `inert` until the DOM has caught up with the state.
    void tick().then(() => drawerEl?.focus())
  }

  function closeDrawer(): void {
    if (!drawerOpen) {
      return
    }
    drawerOpen = false
    if (drawerEl?.contains(document.activeElement) || document.activeElement === document.body) {
      void tick().then(() => drawerToggle?.focus())
    }
  }

  /** A tap on a link inside the drawer is a navigation: the drawer is done even if the route is the same. */
  function drawerClicked(event: MouseEvent): void {
    if ((event.target as Element | null)?.closest?.('a[href]')) {
      closeDrawer()
    }
  }

  function swipeStart(event: PointerEvent): void {
    swipe = event.pointerType === 'touch' ? { x: event.clientX, y: event.clientY } : null
  }

  function swipeEnd(event: PointerEvent): void {
    if (swipe !== null && swipeClosesDrawer(event.clientX - swipe.x, event.clientY - swipe.y)) {
      closeDrawer()
    }
    swipe = null
  }
  let paneOpen = $derived(
    resolvePaneOpen(supporting, readStoredPaneOpen(untrack(() => windowClass))),
  )

  $effect(() => {
    void route
    sheetOpen = false
  })

  $effect(() => {
    if (supporting.kind !== 'sheet') {
      sheetOpen = false
    }
  })

  function toggleSupporting(): void {
    if (supporting.kind === 'sheet') {
      sheetOpen = !sheetOpen
    } else {
      paneOpen = !paneOpen
      writeStoredPaneOpen(windowClass, paneOpen)
    }
  }

  const railed = $derived(supporting.kind === 'pane' && paneOpen)

  /**
   * KAY-165: the two side panels' widths and the list's collapsed state. `lib/panels.ts` holds the
   * arithmetic; this file owns the state and the one place it reaches the layout, two CSS custom
   * properties on `.shell` that `grid-template-columns` reads.
   *
   * Remembered per window class (re-read when the class changes, like the mode). Only medium and
   * expanded have anything to resize: on compact the list is a full screen and Links a sheet. The
   * pane has a width only where it sits *beside* the note (`supportingResizable`); at medium it is
   * below the note, so it has no resizer and no column.
   *
   * What renders is the stored preference clamped to what the window can spare, so a narrow window
   * never rewrites the choice. A drag does not touch state: `Resizer` hands each clamped width to
   * `setLive`, which sets the property directly, and commits once on release.
   */
  let panelPrefs = $derived(readStoredPanels(windowClass))
  let viewportWidth = $state(typeof window === 'undefined' ? 1440 : window.innerWidth)
  $effect(() => {
    const onResize = (): void => {
      viewportWidth = window.innerWidth
    }
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  })

  const resizable = $derived(authed && panelsResizable(windowClass))
  const listShown = $derived(regions.list && resizable)
  const leftOpen = $derived(compact ? drawerOpen : !listShown || panelPrefs.leftOpen)
  const besideRail = $derived(railed && supportingResizable(supporting))
  const rightPref = $derived(clampWidth(panelPrefs.right ?? RIGHT_WIDTH.default, RIGHT_WIDTH))
  const leftWidth = $derived(
    effectiveLeft(
      panelPrefs.left ?? LEFT_WIDTH.default,
      viewportWidth,
      windowClass,
      besideRail ? rightPref : 0,
    ),
  )
  const rightWidth = $derived(
    effectiveRight(rightPref, viewportWidth, windowClass, leftOpen ? leftWidth : 0),
  )
  const leftLimit = $derived(leftMax(viewportWidth, windowClass, besideRail ? rightPref : 0))
  const rightLimit = $derived(rightMax(viewportWidth, windowClass, leftOpen ? leftWidth : 0))

  /** The note column's width, for Split's room check (KAY-179). Only the desktop layouts share the row. */
  const noteWidth = $derived(
    noteColumnWidth(
      viewportWidth,
      listShown && leftOpen ? leftWidth : 0,
      besideRail ? rightWidth : 0,
    ),
  )

  /** What is actually on screen: `mode`, except that Split cannot outlive the room that offers it,
   *  and a route with no note (the empty `/`) is the editor's "pick a note" notice alone. */
  const shownMode: NoteMode = $derived(
    route.name !== 'note' ? 'edit' : modeAvailable(mode, windowClass, noteWidth) ? mode : 'edit',
  )

  /**
   * KAN-1826: the mobile formatting toolbar. `editorCommands` and `editorFocused` come up out of
   * `EditorPane` through two callbacks, so this file never touches the editor itself; the toolbar
   * goes back down the same way, as an interface. It shows while a note is being edited with focus
   * in the editor on a compact or medium window (`toolbarShown`), which is when a soft keyboard is
   * up. `keyboardInset` is only watched while it shows.
   */
  let editorCommands: EditorCommands | null = $state(null)
  let editorFocused = $state(false)
  let keyboardInset = $state(0)

  const toolbarOn = $derived(
    toolbarShown({
      windowClass,
      mode: shownMode,
      focused: editorFocused,
      inNote: route.name === 'note',
    }),
  )

  // A hidden editor (Read) keeps a stale "focused" in Chrome, which fires no blur for it.
  $effect(() => {
    if (shownMode !== 'edit') {
      editorFocused = false
    }
  })

  $effect(() => {
    if (!toolbarOn) {
      keyboardInset = 0
      return
    }
    return watchViewport((inset) => (keyboardInset = inset))
  })

  // The keyboard coming up or the toolbar appearing moves the editor's bottom edge. CodeMirror does
  // not re-reveal the caret on a resize, so ask once the layout has settled.
  $effect(() => {
    if (!toolbarOn) {
      return
    }
    void keyboardInset
    const frame = requestAnimationFrame(() => editorCommands?.revealCaret())
    return () => cancelAnimationFrame(frame)
  })

  let shellEl: HTMLElement | null = $state(null)
  let collapsingTimer: ReturnType<typeof setTimeout> | undefined

  function setLive(property: '--left-col' | '--right-col', width: number): void {
    shellEl?.style.setProperty(property, `${width}px`)
  }

  function commitPanels(next: Partial<typeof panelPrefs>): void {
    panelPrefs = { ...panelPrefs, ...next }
    writeStoredPanels(windowClass, panelPrefs)
  }

  /** The width animation belongs to collapse and expand only: during a drag it would lag the pointer. */
  let animateColumns = $state(false)

  function toggleList(): void {
    animateColumns = true
    clearTimeout(collapsingTimer)
    collapsingTimer = setTimeout(() => (animateColumns = false), 300)
    commitPanels({ leftOpen: !panelPrefs.leftOpen })
  }

  /**
   * KAY-205: which panel the desktop left sidebar shows. `search` is a mode of the sidebar and not
   * a route, so a search stays put while notes open beside it.
   */
  let leftPanel: 'files' | 'search' = $state('files')
  let searchPanel: { focus: () => void } | undefined = $state()

  /** Ctrl/Cmd+Shift+F, or the switcher's button: show the Search panel and put the caret in it. */
  function openSearch(): void {
    if (compact) {
      leftPanel = 'search'
      openDrawer()
      return
    }
    if (!desktop) {
      document.querySelector<HTMLInputElement>('[data-testid="search-input"]')?.focus()
      return
    }
    if (!panelPrefs.leftOpen) {
      toggleList()
    }
    if (leftPanel === 'search') {
      searchPanel?.focus()
    }
    leftPanel = 'search'
  }

  function onShortcut(event: KeyboardEvent): void {
    if (compact && drawerOpen && event.key === 'Escape' && !event.defaultPrevented) {
      closeDrawer()
      return
    }
    if (listShown && isSearchShortcut(event) && !event.defaultPrevented) {
      event.preventDefault()
      openSearch()
      return
    }
    if (
      listShown &&
      (event.ctrlKey || event.metaKey) &&
      !event.altKey &&
      !event.shiftKey &&
      event.key.toLowerCase() === 'b' &&
      !event.defaultPrevented
    ) {
      event.preventDefault()
      toggleList()
    }
  }
  $effect(() => {
    window.addEventListener('keydown', onShortcut)
    return () => window.removeEventListener('keydown', onShortcut)
  })

  /**
   * KAN-1995: the number on the Links and history button. The rail is not mounted while closed, so
   * it cannot say how many notes link here; this is one `GET /backlinks` per opened note, counted
   * as the length of the rows downloaded (ADR 0004: a label, not an aggregate). `null` hides the
   * badge: nothing open, still loading, or the request failed (the rail reports its own failure).
   */
  let backlinkCount: number | null = $state(null)

  let countedRef: string | null = null

  $effect(() => {
    const ref = route.name === 'note' && authed ? route.ref : null
    const railOpen = railed || sheetOpen
    if (ref !== countedRef) {
      countedRef = ref
      backlinkCount = null
    }
    // While the rail is open it is the one asking, and tells us the size (`oncount`).
    if (ref === null || railOpen || supporting.kind === 'none') {
      return
    }
    const abort = new AbortController()
    listBacklinks(ref, { signal: abort.signal }).then(
      (found) => {
        if (!abort.signal.aborted && Array.isArray(found)) {
          backlinkCount = found.length
        }
      },
      () => {},
    )
    return () => abort.abort()
  })

  /** KAN-1997: "Full-width reading" (Settings), a per-browser choice that `Settings` writes. */
  let fullWidthReading = $state(readFullWidthReading())
  $effect(() => watchFullWidthReading((value) => (fullWidthReading = value)))

  $effect(() => onNavigate((next) => (route = next)))

  $effect(() => {
    // The list waits for the workspace lookup: a remembered container the caller has left would be
    // a `404 workspace_not_found`, and the lookup is what falls back to personal. It re-runs when
    // the container changes, so each switch asks the server for that container alone.
    if (!authed || !workspacesLoaded) {
      listing = authed
      return
    }
    listing = true
    const abort = new AbortController()
    // `query` is read directly, which is what makes this effect re-run on every committed search —
    // an empty string sends no `q` at all (backend/app/api/search.py's own rule: a search box that
    // has been cleared must send no `q`, never `q=`), so clearing the box is indistinguishable on
    // the wire from a `note list` that never searched.
    const term = query.trim()
    listNotes({ q: term === '' ? undefined : term, workspace: container, signal: abort.signal })
      .then((found) => (notes = found))
      .catch(absorb)
      .finally(() => (listing = false))
    return () => abort.abort()
  })

  /**
   * KAY-175: the workspaces the caller belongs to. Re-read when this shell becomes authed and
   * whenever the member screen changes one. A remembered container the caller no longer belongs to
   * (left, deleted, or another account's) falls back to personal rather than showing an empty list.
   */
  async function loadWorkspaces(): Promise<void> {
    try {
      workspaces = await listWorkspaces()
      const resolved = resolveContainer(untrack(() => container), workspaces)
      if (resolved !== untrack(() => container)) {
        setContainer(resolved)
      }
    } catch (error) {
      // Only a `401` matters. Anything else leaves the personal space working on its own, which is
      // better than a failed side lookup becoming the open note's error line.
      if (error instanceof ApiError && error.isUnauthenticated) {
        discard(error.message)
      } else if (untrack(() => container) !== null) {
        // Membership could not be checked, so the remembered workspace cannot be trusted either.
        setContainer(null)
      }
    } finally {
      workspacesLoaded = true
    }
  }

  $effect(() => {
    if (authed) {
      void loadWorkspaces()
    }
  })

  /** Make `next` the container in force: remembered, and what was typed or placed for the old one
   *  (a search, the current folder, empty-folder placeholders) is dropped. */
  function setContainer(next: Container): void {
    container = next
    writeStoredContainer(next)
    notes = []
    query = ''
    contextFolder = ''
    placeholders = []
  }

  /** `WorkspaceSwitcher`'s choice. `false` when the unsaved-changes question was answered "stay". */
  function switchContainer(next: Container): boolean {
    if (next === container) {
      return true
    }
    if (!confirmNavigation()) {
      return false
    }
    editorDirty = false
    setContainer(next)
    if (route.name === 'note') {
      navigate('/')
    }
    return true
  }

  /** A note opened by a link or a reload may live in the other container: show that one. */
  $effect(() => {
    const opened = note
    const known = workspaces
    if (opened === null) {
      return
    }
    const target = opened.workspace_id
    if (
      target !== untrack(() => container) &&
      (target === null || known.some((workspace) => workspace.id === target))
    ) {
      setContainer(target)
    }
  })

  // ---- moving a note to another container (ADR 0017 amendment) -------------------------------------

  /** The note whose "Move to workspace…" dialog is open. */
  let moving: Note | null = $state(null)
  /** A line for a screen reader and the eye once a move has landed; clears itself. */
  let notice: string | null = $state(null)
  let noticeTimer: ReturnType<typeof setTimeout> | undefined

  const moveOptions = $derived(moving === null ? [] : moveTargets(workspaces, workspaceOf(moving)))
  /** Whether the list's rows (all in `container`) and the open note offer the move at all. */
  const listCanMove = $derived(moveTargets(workspaces, container).length > 0)
  const noteCanMove = $derived(
    route.name === 'note' && note !== null && moveTargets(workspaces, workspaceOf(note)).length > 0,
  )

  function say(message: string): void {
    notice = message
    clearTimeout(noticeTimer)
    noticeTimer = setTimeout(() => (notice = null), 6000)
  }

  /** `Confirm move`: resolves to the refusal to show in the dialog, or `null` when it is done. */
  async function confirmMove(to: Container): Promise<string | null> {
    const target = moving
    if (target === null) {
      return null
    }
    const from = containerName(workspaces, workspaceOf(target))
    const toName = containerName(workspaces, to)
    const open = note?.ref === target.ref
    if (open && !confirmNavigation()) {
      return 'Your unsaved changes are still in the editor. Save or discard them first.'
    }
    try {
      const stored = await moveNoteToContainer(target.ref, to)
      editorDirty = false
      moving = null
      // It left the container the list shows. An open note is followed: its new container is
      // switched to by the effect that watches `note`, so the person sees where it went.
      notes = notes.filter((found) => found.ref !== stored.ref)
      if (open) {
        note = stored
      }
      say(`Moved "${stored.title}" to ${toName}.`)
      return null
    } catch (error) {
      if (error instanceof ApiError && error.isUnauthenticated) {
        discard(error.message)
        return null
      }
      return moveFailure(error, from, toName)
    }
  }

  /** `Workspaces`' report that a workspace was created, renamed or deleted. */
  async function workspacesChanged(deleted?: number): Promise<void> {
    if (deleted !== undefined && deleted === container) {
      setContainer(null)
    }
    await loadWorkspaces()
  }

  $effect(() => {
    // Reads `route` so it re-runs on navigation, and nothing else — the list above must not refetch
    // every time you open a note.
    const opened = route.name === 'note' ? route.ref : null
    if (opened === null || !authed) {
      note = null
      failure = null
      return
    }
    const abort = new AbortController()
    failure = null
    getNote(opened, { signal: abort.signal })
      .then((found) => (note = found))
      .catch((error: unknown) => {
        note = null
        absorb(error)
      })
    return () => abort.abort()
  })

  /**
   * A failure, sorted into "the credential is no good" and everything else.
   *
   * A `401` is the only status this app can *act* on, and the action is to stop pretending it has a
   * credential. Keyed on the **status** rather than on the error code, for the reason
   * `kaya-cli/failures.py` gives: the backend's code vocabulary grows without this client's
   * knowledge, and `authentication_required` / `invalid_token` are already two codes for one
   * meaning.
   */
  function absorb(error: unknown): void {
    if (error instanceof ApiError && error.isUnauthenticated) {
      discard(error.message)
      return
    }
    failure = describe(error)
  }

  /**
   * The token is stored (the landing state did it); proceed.
   *
   * The `authed` write is what re-runs the effects above, so the note list arrives without a
   * reload. Nothing here touches the credential itself — this function never sees it.
   */
  function accept(): void {
    rejected = null
    failure = null
    authed = true
  }

  /**
   * Forget the credential and go back to the landing state.
   *
   * Reached exactly one way now: the API refusing a request with a `401`. **Clear token** used to be
   * the other way in, and KAN-1791 removed it — it only ever cleared the `sessionStorage` mirror, so
   * clicking it flipped this file to the landing state while the real `kayaauth` cookie session
   * underneath stayed alive server-side; it looked like a sign-out and was not one. Kaya's own
   * sign-out (`Tokens.svelte`, `POST /auth/logout`) is the real way to end a session now, and it ends
   * the thing that actually authenticates this tab rather than a mirror of it.
   *
   * `reason` is the API's message — every remaining caller (`absorb()` below, and the `onexpired`
   * callbacks `GraphView`/`RightRail`/`BacklinksPanel` hand this file) passes one. The parameter stays
   * typed `string | null` regardless, because narrowing it is unrelated churn for a type this function
   * costs nothing to keep general.
   */
  function discard(reason: string | null): void {
    clearToken()
    notes = []
    workspaces = []
    workspacesLoaded = false
    note = null
    failure = null
    query = ''
    rejected = reason
    authed = false
  }

  /**
   * A refusal as one line of prose.
   *
   * The API's own `message` is used verbatim — it is written for a human and the backend never puts
   * a credential in one. Nothing here reads the request, the headers or the credential, so there is
   * no path by which the token reaches this string and therefore the DOM.
   */
  function describe(error: unknown): string {
    if (error instanceof ApiError) {
      return error.message
    }
    if (error instanceof Error && error.name === 'AbortError') {
      return ''
    }
    return error instanceof Error ? error.message : 'Something went wrong.'
  }
</script>

<div
  class="shell"
  class:unauthenticated={!authed}
  class:railed
  class:compact
  class:desktop
  class:animate-columns={animateColumns}
  bind:this={shellEl}
  style:--left-col="{leftOpen ? leftWidth : 0}px"
  style:--right-col="{rightWidth}px"
  class:toolbar-open={toolbarOn}
  data-window-class={windowClass}
>
  {#if compact && authed && regions.list}
    <!-- KAY-209: the phone bar. Round buttons float over the page (the reference's note view has no
         bar): the sidebar toggle at the left, and on a note the Read | Edit switch and the Links
         button. The drawer, the sheet and the keyboard toolbar are the only other chrome. -->
    <header class="phonebar" inert={drawerOpen} data-testid="phone-bar">
      <button
        type="button"
        class="round"
        bind:this={drawerToggle}
        aria-expanded={drawerOpen}
        aria-controls="list-panel"
        onclick={openDrawer}
        aria-label="Open sidebar"
        title="Open sidebar"
        data-testid="open-drawer"
      >
        <NavIcon name="left-open" size={22} />
      </button>
      {#if route.name === 'note'}
        <div class="phone-mode">
          <ModeSwitch mode={shownMode} {windowClass} onchange={chooseMode} />
        </div>
      {/if}
      {#if supporting.kind !== 'none'}
        <button
          type="button"
          class="round details-toggle"
          class:on={sheetOpen}
          aria-expanded={sheetOpen}
          aria-haspopup="dialog"
          onclick={toggleSupporting}
          aria-label="Links and history"
          title="Links and history"
          data-testid="toggle-details"
        >
          <NavIcon name={sheetOpen ? 'panel-open' : 'panel'} size={22} />
          {#if backlinkCount !== null && backlinkCount > 0}
            <span class="badge" data-testid="toggle-details-count">{backlinkCount > 99 ? '99+' : backlinkCount}</span>
          {/if}
        </button>
      {/if}
    </header>
  {:else if !desktop}
  <header class="topbar">
    {#if listShown}
      <!-- KAY-165: collapses the note list to zero width. Ctrl/Cmd+B does the same. -->
      <button
        class="toggle list-toggle"
        class:on={!leftOpen}
        aria-expanded={leftOpen}
        aria-controls="list-panel"
        aria-keyshortcuts="Control+B Meta+B"
        onclick={toggleList}
        aria-label={leftOpen ? 'Hide note list' : 'Show note list'}
        title={leftOpen ? 'Hide note list (Ctrl+B)' : 'Show note list (Ctrl+B)'}
        data-testid="toggle-list"
      >
        <NavIcon name={leftOpen ? 'left-close' : 'left-open'} />
      </button>
    {/if}
    <a class="brand" href="/" onclick={(event) => interceptClick(event, '/')}>
      <Logo size={26} />
      <span>kaya</span>
    </a>
    <span class="tagline">markdown for humans and agents</span>
    {#if supporting.kind !== 'none'}
      <!-- KAN-1827: one button, two surfaces. A sheet is a dialog the button opens; a pane is a
           region the button shows and hides. -->
      <button
        class="toggle details-toggle"
        class:on={supporting.kind === 'sheet' ? sheetOpen : paneOpen}
        aria-expanded={supporting.kind === 'sheet' ? sheetOpen : paneOpen}
        aria-haspopup={supporting.kind === 'sheet' ? 'dialog' : undefined}
        aria-controls={supporting.kind === 'pane' ? 'supporting-pane' : undefined}
        onclick={toggleSupporting}
        aria-label="Links and history"
        title="Links and history"
        data-testid="toggle-details"
      >
        <NavIcon name={(supporting.kind === 'sheet' ? sheetOpen : paneOpen) ? 'panel-open' : 'panel'} />
        {#if backlinkCount !== null && backlinkCount > 0}
          <span class="badge" data-testid="toggle-details-count">{backlinkCount > 99 ? '99+' : backlinkCount}</span>
        {/if}
      </button>
    {/if}
  </header>
  {/if}

  {#if regions.nav && !desktop}
    <NavColumn {route} />
  {/if}

  {#if route.name === 'tokens' && !authed}
    <main>
      <Tokens onaccept={accept} />
    </main>
  {:else if route.name === 'device'}
    <main>
      <DeviceApproval />
    </main>
  {:else if authed}
    {#if regions.list}
      <!-- KAY-165: the wrapper is what collapses (and goes `inert`, so a zero-width list is not
           tabbable); the sidebar inside keeps its own layout. -->
      <div
        class="list-panel"
        class:open={compact && drawerOpen}
        id="list-panel"
        inert={!leftOpen}
        bind:this={drawerEl}
        tabindex={compact ? -1 : undefined}
        role={compact && drawerOpen ? 'dialog' : undefined}
        aria-modal={compact && drawerOpen ? 'true' : undefined}
        aria-label={compact && drawerOpen ? 'Sidebar' : undefined}
        onclick={compact ? drawerClicked : undefined}
        onpointerdown={compact ? swipeStart : undefined}
        onpointerup={compact ? swipeEnd : undefined}
        onpointercancel={compact ? () => (swipe = null) : undefined}
        data-testid="list-panel"
      >
        {#if desktop}
          <SidebarChrome
            part="top"
            {route}
            ontoggle={toggleList}
            searchOpen={leftPanel === 'search'}
            onsearch={() => (leftPanel === 'search' ? (leftPanel = 'files') : openSearch())}
            onleavesearch={() => (leftPanel = 'files')}
          />
        {/if}
        <WorkspaceSwitcher {workspaces} {container} onswitch={switchContainer} />
        {#if (desktop || compact) && leftPanel === 'search'}
          <SearchPanel bind:this={searchPanel} {route} {container} onunauthenticated={discard} />
        {:else}
        <Sidebar
          {notes}
          {route}
          loading={listing}
          {query}
          {placeholders}
          {contextFolder}
          canWrite={containerWritable}
          onsearch={search}
          oncreate={(folder) => createAndOpen(folder)}
          onfolder={folderClicked}
          onmove={moveNoteTo}
          onrenamenote={renameNoteTitle}
          onrenamefolder={renameFolderTo}
          onmovetoworkspace={listCanMove ? (target) => (moving = target) : undefined}
          onnewfolder={addPlaceholder}
        />
        {/if}
        {#if desktop}
          <SidebarChrome part="footer" {route} />
        {:else if compact}
          <DrawerFooter {route} panel={leftPanel} onpanel={(next) => (leftPanel = next)} />
        {/if}
      </div>
      {#if compact && drawerOpen}
        <div class="drawer-scrim" role="presentation" onclick={closeDrawer} data-testid="drawer-scrim"></div>
      {/if}
      {#if listShown && leftOpen}
        <Resizer
          side="left"
          label="Resize note list"
          controls="list-panel"
          value={leftWidth}
          min={LEFT_WIDTH.min}
          max={leftLimit}
          fallback={clampWidth(LEFT_WIDTH.default, { ...LEFT_WIDTH, max: leftLimit })}
          onlive={(w) => setLive('--left-col', w)}
          oncommit={(w) => commitPanels({ left: w })}
        />
      {/if}
    {/if}
    {#if regions.main}
      <main inert={compact && drawerOpen}>
        {#if desktop}
          <PaneHeader
            {route}
            {note}
            {windowClass}
            {noteWidth}
            mode={shownMode}
            {leftOpen}
            {paneOpen}
            {backlinkCount}
            canCreate={containerWritable}
            onmovetoworkspace={noteCanMove ? () => (moving = note) : undefined}
            onmode={chooseMode}
            ontoggleleft={toggleList}
            ontogglepane={toggleSupporting}
            oncreate={() => createAndOpen()}
          />
        {/if}
        <div class="main-body">
        {#if route.name === 'unknown'}
          <p class="notice">
            Nothing lives at <code>{route.path}</code>. Pick a note from the list.
          </p>
        {:else if route.name === 'graph'}
          <!-- KAN-1050: read-only, so it takes no note-lifecycle callbacks — `onexpired` is the one
               failure it cannot absorb itself, for the same reason `BacklinksPanel`'s cannot. -->
          <GraphView {container} onexpired={discard} />
        {:else if route.name === 'trash'}
          <!-- KAY-139: reads and writes the trash only; a restore is reported through `onrestored`. -->
          <TrashView {container} onrestored={trashRestored} onexpired={discard} />
        {:else if route.name === 'workspaces'}
          <!-- KAY-175: members and roles. Reports changes so the switcher and list follow. -->
          <SettingsLayout {route} {windowClass}>
            <Workspaces {workspaces} onchange={workspacesChanged} onexpired={discard} />
          </SettingsLayout>
        {:else if route.name === 'settings'}
          <!-- KAN-1815: reads and writes one resource (`/api/v1/preferences`), no note-lifecycle
               callbacks, for the same reason `PandanConnect` below has none. -->
          <SettingsLayout {route} {windowClass}>
            <Settings section={route.section} />
          </SettingsLayout>
        {:else if route.name === 'tokens'}
          <!-- KAY-188: inside the same frame as every other Settings page, at every width. -->
          <SettingsLayout {route} {windowClass}><Tokens onaccept={accept} /></SettingsLayout>
        {:else if route.name === 'pandan'}
          <!-- ADR 0012's amendment (KAN-1741): connecting a pandan account has no note-lifecycle
               callbacks of its own either, for the same reason `GraphView` above has none — it
               reads and writes exactly one resource (`/api/v1/pandan-link`) that no other region
               touches. -->
          <SettingsLayout {route} {windowClass}><PandanConnect /></SettingsLayout>
        {:else}
          <!--
            The editor and its preview, side by side. `EditorPane` is **outside** the `{#if}` below on
            purpose (see `mode`), and the preview is its **sibling** rather than anything nested
            in it — PLAN §S9: Svelte never renders inside CM6's subtree. The document travels from
            one to the other through `ondocument` and `liveDocument`, which is a published prop
            rather than a reach into the editor's internals; see `liveDocument` on why it is not
            `note.body`.
          -->
          <div class="note-screen" style:--kb-inset="{keyboardInset}px">
            {#if route.name === 'note' && !desktop && !compact}
              <!-- KAN-1819: above the note, not in the header — it is about this note. A sibling of
                   `.split`, so it can never be the thing that remounts the editor. On a phone the
                   switch lives in the phone bar (KAY-209). -->
              <div class="mode-bar">
                <ModeSwitch mode={shownMode} {windowClass} onchange={chooseMode} />
              </div>
            {/if}
            <div
              class="split"
              data-mode={shownMode}
              style:--reading-measure={readingMeasure(fullWidthReading)}
            >
              <!-- A workspace note waits for the role lookup: the editor decides once, at mount, whether
                   it is editable, so mounting it before the role is known could freeze an editor
                   read-only. -->
              <EditorPane
                note={workspaceOf(note) !== null && !workspacesLoaded ? null : note}
                mode={shownMode}
                error={failure === '' ? null : failure}
                ondocument={publishDocument}
                ondirty={noteDirty}
                ondeleted={noteDeleted}
                onupdated={noteUpdated}
                oncommands={(next) => (editorCommands = next)}
                onfocuschange={(focused) => (editorFocused = focused)}
                readonly={noteReadonly}
                workspaceName={noteWorkspaceName}
                focusTitle={note !== null && note.ref === focusTitleRef}
                ontitlefocused={() => (focusTitleRef = null)}
              />
              {#if shownMode !== 'edit'}
                <PreviewPane {note} source={liveDocument} reading={shownMode === 'read'} />
              {/if}
            </div>
            {#if toolbarOn}
              <EditorToolbar commands={editorCommands} inset={keyboardInset} />
            {/if}
          </div>
        {/if}
        </div>
      </main>
    {/if}
    {#if desktop && route.name === 'note' && note !== null}
      <StatusBar backlinks={backlinkCount} text={liveDocument !== '' ? liveDocument : note.body} mode={shownMode} />
    {/if}
    {#if railed}
      <!--
        KAN-568's rail — the fourth region, and **outside `main` on purpose** (see `railed`). It
        takes the note rather than the route's ref, so it never asks about a ref the note fetch has
        not confirmed exists, and it hands a `401` back to `discard()` because this file owns the
        credential lifecycle and no region may absorb one. R13/KAN-1064 added a second tab
        (`RightRail.svelte`) beside the original Backlinks one; `onrestored` is the one seam that
        tab needed from this file, because a restore has to reach the open `note`, not just the
        sidebar row (see `noteRestored`).
      -->
      <RightRail {note} onexpired={discard} onrestored={noteRestored} oncount={(n) => (backlinkCount = n)} />
      {#if besideRail}
        <Resizer
          side="right"
          label="Resize links and history"
          controls="supporting-pane"
          value={rightWidth}
          min={RIGHT_WIDTH.min}
          max={rightLimit}
          fallback={clampWidth(RIGHT_WIDTH.default, { ...RIGHT_WIDTH, max: rightLimit })}
          onlive={(w) => setLive('--right-col', w)}
          oncommit={(w) => commitPanels({ right: w })}
        />
      {/if}
    {/if}
    {#if supporting.kind === 'sheet' && sheetOpen}
      <BottomSheet label="Links and history" onclose={() => (sheetOpen = false)}>
        <RightRail id="sheet-rail" {note} onexpired={discard} onrestored={noteRestored} oncount={(n) => (backlinkCount = n)} />
      </BottomSheet>
    {/if}
    {#if moving !== null && moveOptions.length > 0}
      <MoveNoteDialog
        title={moving.title === '' ? moving.ref : moving.title}
        from={containerName(workspaces, workspaceOf(moving))}
        targets={moveOptions}
        onconfirm={confirmMove}
        oncancel={() => (moving = null)}
      />
    {/if}
    {#if notice !== null}
      <p class="notice-toast" role="status" data-testid="move-notice">{notice}</p>
    {/if}
  {:else}
    <!-- KAN-555's landing state. KAN-1791 removed its paste form — GitHub sign-in is a full-page
         redirect now, so this file hands it `rejected` and never sees a token at all. -->
    <Landing {rejected} onaccept={accept} />
  {/if}
</div>

<style>
  /*
    KAN-1818. Written base = medium (600-839px): a slim nav rail, the list beside the note, the
    rail *below* the note. `min-width: 840px` is expanded (the original four regions);
    `max-width: 599.98px` is compact (one column, the list a drawer). The numbers
    mirror `lib/windowClass.ts` and `tests/window-class.test.ts` checks them. Every grid track that
    holds content is `minmax(0, …)`, so nothing keeps a laptop-width minimum on a phone.
  */
  .shell {
    display: grid;
    grid-template-areas: 'topbar topbar' 'nav main';
    grid-template-columns: 3.75rem minmax(0, 1fr);
    grid-template-rows: auto minmax(0, 1fr);
    height: 100dvh;
  }

  /* The list region, whenever there is one (`Sidebar` places itself by class, below). */
  .shell:has(> .list-panel) {
    grid-template-areas: 'topbar topbar topbar' 'nav sidebar main';
    grid-template-columns: 3.75rem var(--left-col, 300px) minmax(0, 1fr);
  }

  /* KAY-165: only collapse and expand animate; a drag sets the property directly and must not lag. */
  .shell.animate-columns {
    transition: grid-template-columns 200ms ease;
  }

  @media (prefers-reduced-motion: reduce) {
    .shell.animate-columns {
      transition: none;
    }
  }

  /* KAN-568's fourth region, present only while a note route is open (see `railed`): below the
     document on medium, beside it on expanded. The list spans both rows (named twice) because it is
     a column, not something that stacks. */
  .shell.railed {
    grid-template-areas: 'topbar topbar topbar' 'nav sidebar main' 'nav sidebar rail';
    grid-template-columns: 3.75rem var(--left-col, 300px) minmax(0, 1fr);
    grid-template-rows: auto minmax(0, 1fr) auto;
  }

  .shell.railed > :global(.right-rail) {
    max-height: 40dvh;
    border-top: 1px solid var(--outline-variant);
    border-left: 0;
  }

  /* No sidebar, no nav column, without a credential: there is nothing to list or switch between,
     and either one beside a sign-in page reads as a broken app rather than as a locked one. */
  .shell.unauthenticated {
    grid-template-areas: 'topbar' 'main';
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto minmax(0, 1fr);
  }

  @media (min-width: 840px) {
    .shell {
      grid-template-columns: 7rem minmax(0, 1fr);
    }

    .shell:has(> .list-panel) {
      grid-template-columns: 7rem var(--left-col, 300px) minmax(0, 1fr);
    }

    .shell.railed {
      grid-template-areas: 'topbar topbar topbar topbar' 'nav sidebar main rail';
      grid-template-columns: 7rem var(--left-col, 300px) minmax(0, 1fr) var(--right-col, 300px);
      grid-template-rows: auto minmax(0, 1fr);
    }

    .shell.railed > :global(.right-rail) {
      max-height: none;
      border-top: 0;
      border-left: 1px solid var(--outline-variant);
    }

    .shell.unauthenticated {
      grid-template-columns: minmax(0, 1fr);
    }
  }

  .topbar {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    grid-area: topbar;
    min-width: 0;
    padding: 0.85rem 1.25rem;
    background: var(--surface-container-low);
    border-bottom: 1px solid var(--outline-variant);
  }

  /* The right-panel toggle sits at the right edge of the bar (the list toggle is on the left). */
  .topbar > .details-toggle {
    margin-left: auto;
  }

  .topbar > .list-toggle {
    margin-left: -0.5rem;
  }

  .brand {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
  }

  .brand,
  .back {
    color: inherit;
    font-size: var(--type-title-medium-size);
    font-weight: 600;
    letter-spacing: -0.01em;
    text-decoration: none;
  }

  .tagline {
    color: var(--on-surface-variant);
    font-size: var(--type-body-medium-size);
  }

  /* KAY-165: the list's wrapper collapses by width, so it clips; the sidebar fills it. */
  .list-panel {
    grid-area: sidebar;
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
  }

  .list-panel > :global(.sidebar) {
    flex: 1;
    min-height: 0;
  }

  /* The resizers sit on the edge of the panel they resize (`Resizer.svelte` offsets them). */
  .shell > :global(.resizer.left) {
    grid-area: sidebar;
  }

  .shell > :global(.resizer.right) {
    grid-area: rail;
  }

  /* R13/KAN-1064 wrapped the fourth region in `RightRail.svelte` (the tab strip beside Backlinks),
     so the direct child under `.shell` is `.right-rail`; `BacklinksPanel`'s own `.rail` is one level
     deeper. */
  .shell > :global(.right-rail) {
    grid-area: rail;
  }

  /* Same door as `.sidebar` above: the child component owns its own element, so the parent places
     it by class rather than by wrapping it in a div that exists only to be positioned. */
  .shell > :global(.landing) {
    grid-area: main;
  }

  main {
    grid-area: main;
    min-width: 0;
    min-height: 0;
    overflow-y: auto;
  }

  /* KAN-1819: the note screen is the mode switch above the document area. `.split` fills what the
     switch leaves; `min-height: 0` lets its grid track (and the editor's own scrolling) shrink. */
  .note-screen {
    display: flex;
    flex-direction: column;
    height: 100%;
    min-height: 0;
  }

  /* KAN-1826: the toolbar is fixed to the visible bottom, so the editor stops above it: the
     keyboard's inset plus the toolbar's own height (2.75rem, `EditorToolbar`'s button). */
  .shell.toolbar-open .note-screen {
    padding-bottom: calc(var(--kb-inset, 0px) + 2.75rem);
  }

  .mode-bar {
    flex: none;
    padding: 0.75rem 1.5rem 0;
  }

  /* One track by default (Edit). `minmax(0, …)` always, not `1fr`: a `1fr` track has an `auto`
     minimum, so one long unbroken line in a fenced code block would widen the editor and push the
     preview off the pane. */
  .split {
    display: grid;
    flex: 1;
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr);
    min-height: 0;
  }

  /* Edit: the editor fills the pane (KAN-1997); there is no measure to protect while typing. */
  .split[data-mode='edit'] > :global(.pane) {
    width: 100%;
  }

  /* Read: the document alone, in a full-width pane. The editor is still mounted inside `.pane`,
     hidden by `EditorPane`'s own `reading` class; the page scrolls, not the box. The comfortable
     line length is not a cap on the pane (that would also squeeze tables, code and images): the
     preview applies `--reading-measure` (set on `.split` from `lib/preferences.ts`, `none` for
     "Full-width reading") to its running text only. */
  .split[data-mode='read'] {
    display: block;
    overflow-y: auto;
  }

  /* Split (expanded only): editor 55 / preview 45. */
  .split[data-mode='split'] {
    grid-template-columns: minmax(0, 55fr) minmax(0, 45fr);
  }

  /* Under about a laptop's width two columns are two cramped columns. Stacking keeps both usable, and
     the editor stays first so the thing you type in is the thing you see. */
  @media (max-width: 60rem) {
    .split[data-mode='split'] {
      grid-template-columns: minmax(0, 1fr);
      grid-template-rows: auto;
      flex: none;
    }
  }

  /* KAN-1995: an icon button (the right-panel icon) with the backlink count as a badge. */
  .toggle {
    position: relative;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2.5rem;
    height: 2.5rem;
    padding: 0;
    border: 0;
    border-radius: var(--shape-full);
    background: transparent;
    color: var(--on-surface-variant);
    cursor: pointer;
    font: inherit;
  }

  .toggle:hover {
    background: var(--layer-hover);
  }

  .toggle.on {
    background: var(--secondary-container);
    color: var(--on-secondary-container);
  }

  :is(.toggle, .round) .badge {
    position: absolute;
    top: 0.1rem;
    right: 0.05rem;
    min-width: 1.1rem;
    padding: 0 0.25rem;
    border-radius: var(--shape-full);
    background: var(--primary);
    color: var(--on-primary);
    font-size: var(--type-label-small-size);
    font-weight: 600;
    line-height: 1.1rem;
    text-align: center;
  }

  .notice-toast {
    position: fixed;
    bottom: var(--space-4);
    left: 50%;
    transform: translateX(-50%);
    z-index: 62;
    margin: 0;
    padding: var(--space-2) var(--space-4);
    background: var(--inverse-surface);
    color: var(--inverse-on-surface);
    border-radius: var(--shape-sm);
  }

  .notice {
    max-width: 34rem;
    margin: 0;
    padding: 1.5rem;
    color: var(--on-surface-variant);
  }

  /*
    Compact (KAY-209): one column. No navigation bar: the list is a drawer over the note (the phone
    section of NOTE-62), opened from the round button in the phone bar, and the drawer's own footer
    holds Files, Search, Graph and Settings. The page keeps clear of the notch and home bar with
    the safe-area insets (the viewport meta has `viewport-fit=cover`).
  */
  @media (max-width: 599.98px) {
    .shell,
    .shell:has(> .list-panel),
    .shell.unauthenticated {
      grid-template-areas: 'topbar' 'main';
      grid-template-columns: minmax(0, 1fr);
      grid-template-rows: auto minmax(0, 1fr);
      padding: env(safe-area-inset-top, 0px) env(safe-area-inset-right, 0px) env(safe-area-inset-bottom, 0px)
        env(safe-area-inset-left, 0px);
    }

    /* The list is a drawer here, so a resizer has no edge to sit on. Hiding it also keeps the one
       frame between a resize and the re-render (old DOM, new CSS) from overflowing sideways. */
    .shell > :global(.resizer) {
      display: none;
    }

    .phonebar {
      display: flex;
      grid-area: topbar;
      align-items: center;
      gap: var(--space-2);
      min-width: 0;
      padding: var(--space-2) var(--space-3);
    }

    .phone-mode {
      flex: 1;
      min-width: 0;
    }

    /* A round control that floats over the page: a tonal circle, a shadow only because it floats. */
    .round {
      position: relative;
      display: inline-flex;
      flex: none;
      align-items: center;
      justify-content: center;
      width: 2.75rem;
      height: 2.75rem;
      padding: 0;
      border: 0;
      border-radius: var(--shape-full);
      background: var(--surface-container-high);
      box-shadow: var(--elevation-float);
      color: var(--on-surface);
      cursor: pointer;
    }

    .round.on {
      background: var(--secondary-container);
      color: var(--on-secondary-container);
    }

    /* Without a note there is only the one button: keep it left, whatever follows. */
    .phonebar > .details-toggle {
      margin-left: auto;
    }

    .phone-mode + .details-toggle {
      margin-left: 0;
    }

    /* The list is the drawer: off-screen and `inert` while closed (the wrapper sets it), a modal
       panel over the dimmed page while open. */
    .list-panel {
      position: fixed;
      inset: 0 auto 0 0;
      z-index: 40;
      width: min(328px, 86vw);
      padding: env(safe-area-inset-top, 0px) 0 env(safe-area-inset-bottom, 0px) env(safe-area-inset-left, 0px);
      border-radius: 0 var(--shape-xl) var(--shape-xl) 0;
      background: var(--surface-container);
      outline: none;
      transform: translateX(-100%);
      visibility: hidden;
    }

    .list-panel.open {
      transform: none;
      visibility: visible;
    }

    /* A leftward swipe closes the drawer, so the browser must not claim a horizontal drag. The
       effective touch-action stops at the nearest scroll container (the list), hence the `*`. */
    .list-panel,
    .list-panel :global(*) {
      touch-action: pan-y;
    }

    .list-panel > :global(.sidebar) {
      border-right: 0;
    }

    .drawer-scrim {
      position: fixed;
      inset: 0;
      z-index: 39;
      background: color-mix(in srgb, var(--scrim) 40%, transparent);
    }

    @media (prefers-reduced-motion: no-preference) {
      .list-panel {
        transition:
          transform 0.25s ease-out,
          visibility 0s linear 0.25s;
      }

      .list-panel.open {
        transition: transform 0.25s ease-out;
      }

      .drawer-scrim {
        animation: scrim-in 0.2s ease-out;
      }

      @keyframes scrim-in {
        from {
          opacity: 0;
        }
      }
    }

    /* KAY-209: the toolbar takes the bottom edge while a note is being edited (the keyboard is up). */
    .shell.toolbar-open .phonebar {
      padding-block: var(--space-1);
    }

    /* KAN-1826: a phone's keyboard leaves about half the screen. While the editor has focus the
       document gets it: the title and path step aside, and the editor may shrink below its usual
       minimum. The mode switch stays in the bar: on an iPhone there is no key to dismiss the
       keyboard, and switching to Read is how a person leaves editing. Everything is back once focus
       leaves. */
    .shell.toolbar-open .note-screen :global(.pane > header) {
      display: none;
    }

    .shell.toolbar-open .note-screen :global(.editor-host) {
      min-height: 0;
    }

    .shell.toolbar-open .note-screen :global(.pane) {
      gap: 0.5rem;
      padding-block: 0.5rem;
    }

    .topbar {
      align-items: center;
      gap: 0.5rem;
      min-height: 3.5rem;
      padding: 0.25rem 1rem;
    }

    .tagline {
      display: none;
    }
  }

  /*
    KAY-197: the desktop layout (expanded, signed in), measured from Obsidian 1.16.2 in NOTE-62: no
    topbar and no nav column. The left sidebar runs the full height (its own top row and footer
    sit inside it), the note column has a tab bar and view header, the right sidebar is `.right-rail`.
    Placed after the media blocks above so it wins by order as well as by the extra class.
  */
  .shell.desktop,
  .shell.desktop:has(> .list-panel) {
    grid-template-areas: 'sidebar main';
    grid-template-columns: var(--left-col, var(--sidebar-width)) minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr);
  }

  .shell.desktop.railed {
    grid-template-areas: 'sidebar main rail';
    grid-template-columns: var(--left-col, var(--sidebar-width)) minmax(0, 1fr) var(--right-col, var(--sidebar-width));
  }

  .shell.desktop > .list-panel {
    background: var(--surface-container);
  }

  /* Not while collapsed (`inert`): the panel is 0px wide and a border would leave a 1px sliver. */
  .shell.desktop > .list-panel:not([inert]) {
    border-right: 1px solid var(--outline-variant);
  }

  .shell.desktop > .list-panel > :global(.sidebar) {
    border-right: 0;
  }

  .shell.desktop > main {
    display: flex;
    flex-direction: column;
    overflow: hidden;
    background: var(--surface);
  }

  .shell.desktop .main-body {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-height: 0;
    overflow-y: auto;
  }

  .shell.desktop .note-screen {
    flex: 1;
    height: auto;
  }

  .shell.desktop.railed > :global(.right-rail) {
    max-height: none;
    border-top: 0;
    border-left: 1px solid var(--outline-variant);
  }

  /* Outside the desktop layout the wrapper is not a box: `main` keeps its one scrolling child. */
  .main-body {
    display: contents;
  }
</style>
