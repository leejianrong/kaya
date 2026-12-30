<script lang="ts">
  import { ApiError } from '../lib/api'
  import { listTrash, purgeNote, restoreNote } from '../lib/notes'
  import type { TrashedNote } from '../lib/types'
  import type { Container } from '../lib/workspaces'

  /**
   * KAY-139's `/trash`: what was deleted, with Restore and a two-step "Delete forever".
   *
   * **A route-level view like `GraphView`**, not a rail: it is about the whole corpus, so it is
   * `App.svelte`'s `main` for `route.name === 'trash'`, reached from Settings. It owns its list
   * (fetch once per mount; a restore or purge drops the row locally rather than re-asking), and
   * reports the one thing the rest of the app must know, a restore, through `onrestored` so the
   * note list can show the note again. A `401` is `App.svelte`'s to handle (`onexpired`).
   *
   * **Purge is two clicks, never a prompt**: the first arms the button ("Confirm delete forever?"),
   * the second deletes, the same shape as the editor's Delete (KAN-1041). Restore needs no
   * confirmation because it is the undo. Text interpolation only, never `{@html}`.
   */
  const {
    container,
    onrestored,
    onexpired,
  }: {
    /** The container the switcher has chosen (KAY-175): the server lists only its trash. */
    container: Container
    /** A note was restored: the ref to open, and the note list needs a refresh. */
    onrestored: (ref: string) => void
    /** The API refused the credential; see `GraphView.svelte`'s identical prop. */
    onexpired: (reason: string) => void
  } = $props()

  let loading = $state(true)
  let failure: string | null = $state(null)
  let notes: TrashedNote[] = $state([])
  /** The ref whose "Delete forever" has been clicked once, or `null`. */
  let armed: string | null = $state(null)
  let busy: string | null = $state(null)

  function absorb(error: unknown, fallback: string): void {
    if (error instanceof ApiError && error.isUnauthenticated) {
      onexpired(error.message)
      return
    }
    failure = error instanceof Error ? error.message : fallback
  }

  $effect(() => {
    let live = true
    loading = true
    listTrash({ workspace: container }).then(
      (found) => {
        if (live) {
          notes = found
          loading = false
        }
      },
      (error: unknown) => {
        if (live) {
          absorb(error, 'Could not load the trash.')
          loading = false
        }
      },
    )
    return () => {
      live = false
    }
  })

  function label(note: TrashedNote): string {
    return note.title === '' ? note.ref : note.title
  }

  async function restore(note: TrashedNote): Promise<void> {
    busy = note.ref
    failure = null
    try {
      await restoreNote(note.ref)
      notes = notes.filter((found) => found.ref !== note.ref)
      onrestored(note.ref)
    } catch (error) {
      absorb(error, 'Could not restore the note.')
    } finally {
      busy = null
    }
  }

  async function purge(note: TrashedNote): Promise<void> {
    if (armed !== note.ref) {
      armed = note.ref
      return
    }
    busy = note.ref
    failure = null
    try {
      await purgeNote(note.ref)
      notes = notes.filter((found) => found.ref !== note.ref)
    } catch (error) {
      absorb(error, 'Could not delete the note.')
    } finally {
      busy = null
      armed = null
    }
  }
</script>

<section class="trash" data-testid="trash-page">
  <h1>Trash</h1>
  <p class="help">
    Deleted notes stay here, with their ref and history, until you delete them for good. Links to a
    trashed note show as unresolved until it is restored.
  </p>

  {#if loading}
    <p data-testid="trash-loading">Loading the trash…</p>
  {:else if notes.length === 0 && failure === null}
    <p data-testid="trash-empty">The trash is empty.</p>
  {:else}
    <ul>
      {#each notes as note (note.ref)}
        <li data-testid="trash-row">
          <span class="title">{label(note)}</span>
          <span class="ref">{note.ref}</span>
          <span class="when">trashed {new Date(note.deleted_at).toLocaleDateString()}</span>
          <button
            type="button"
            onclick={() => restore(note)}
            disabled={busy === note.ref}
            data-testid="trash-restore"
          >
            Restore
          </button>
          <button
            type="button"
            class="purge"
            onclick={() => purge(note)}
            disabled={busy === note.ref}
            data-testid="trash-purge"
          >
            {armed === note.ref ? 'Confirm delete forever?' : 'Delete forever'}
          </button>
        </li>
      {/each}
    </ul>
  {/if}

  {#if failure}
    <p class="refused" role="alert" data-testid="trash-error">{failure}</p>
  {/if}
</section>

<style>
  .trash {
    max-width: 40rem;
    padding: 3rem 1.5rem;
  }

  h1 {
    margin: 0 0 0.5rem;
    font-size: var(--type-title-large-size);
  }

  .help {
    color: var(--on-surface-variant);
  }

  ul {
    list-style: none;
    margin: 1rem 0 0;
    padding: 0;
  }

  li {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0.25rem 0.75rem;
    padding: 0.75rem 0;
    border-bottom: 1px solid var(--outline-variant);
  }

  .title {
    font-weight: 500;
  }

  .ref,
  .when {
    color: var(--on-surface-variant);
    font-size: 0.875rem;
  }

  .when {
    flex: 1;
  }

  .purge {
    color: var(--error);
  }

  .refused {
    color: var(--error);
  }
</style>
