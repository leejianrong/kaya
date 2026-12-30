<!--
  KAY-205: the desktop Search panel, a third panel in the left sidebar beside Notes (NOTE-62's
  Obsidian reference, screen 11). One query box that searches as you type, a row of operator hints,
  and results grouped by note: title and path, then the lines that matched. Up/Down moves through
  the notes from the box, Enter opens one.

  The query is sent raw: the operators are parsed by the server (`backend/app/search_query.py`), so
  this component has no grammar of its own. It owns its results; the explorer's committed query is
  App's and is left alone.
-->
<script lang="ts">
  import { untrack } from 'svelte'

  import { ApiError } from '../lib/api'
  import { listNotes } from '../lib/notes'
  import { navigate, routeHref, type Route } from '../lib/router'
  import {
    OPERATOR_HINTS,
    appendOperator,
    moveSelection,
    resultSummary,
    type OperatorHint,
  } from '../lib/search'
  import type { Note } from '../lib/types'
  import type { Container } from '../lib/workspaces'
  import MatchLines from './MatchLines.svelte'

  const {
    route,
    container,
    onunauthenticated,
    delay = 250,
  }: {
    route: Route
    container: Container
    /** A `401` from the search: App discards the credential. */
    onunauthenticated?: (message: string) => void
    /** Milliseconds of quiet before a typed query is sent. */
    delay?: number
  } = $props()

  let draft = $state('')
  let results: Note[] = $state([])
  let searching = $state(false)
  let failure: string | null = $state(null)
  let active = $state(-1)
  let input: HTMLInputElement | undefined = $state()

  /** The term in force: trimmed, and `''` means no request at all (a blank `q` is a `400`). */
  const term = $derived(draft.trim())
  const openRef = $derived(route.name === 'note' ? route.ref : null)

  $effect(() => {
    const current = term
    const where = container
    if (current === '') {
      results = []
      searching = false
      failure = null
      active = -1
      return
    }
    searching = true
    const abort = new AbortController()
    const timer = setTimeout(() => {
      listNotes({ q: current, workspace: where, signal: abort.signal })
        .then((found) => {
          results = found
          failure = null
          active = untrack(() => (found.length > 0 ? 0 : -1))
        })
        .catch((error: unknown) => {
          if (abort.signal.aborted) return
          results = []
          if (error instanceof ApiError && error.isUnauthenticated) {
            onunauthenticated?.(error.message)
          }
          failure = error instanceof Error ? error.message : 'Search failed.'
        })
        .finally(() => {
          if (!abort.signal.aborted) searching = false
        })
    }, delay)
    return () => {
      clearTimeout(timer)
      abort.abort()
    }
  })

  /** Focus and select, for Ctrl/Cmd+Shift+F pressed while the panel is already open. */
  export function focus(): void {
    input?.focus()
    input?.select()
  }

  $effect(() => {
    untrack(focus)
  })

  function open(note: Note): void {
    navigate(`/notes/${note.ref}`)
  }

  function keydown(event: KeyboardEvent): void {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      active = moveSelection(active, results.length, event.key)
    } else if (event.key === 'Enter' && active >= 0 && results[active] !== undefined) {
      event.preventDefault()
      open(results[active])
    } else if (event.key === 'Escape' && draft !== '') {
      event.preventDefault()
      draft = ''
    }
  }

  function hint(operator: OperatorHint): void {
    draft = appendOperator(draft, operator.insert)
    input?.focus()
    if (operator.insert === '""') {
      const at = draft.length - 1
      queueMicrotask(() => input?.setSelectionRange(at, at))
    }
  }

  $effect(() => {
    // Keep the highlighted result in view as the arrows move it.
    if (active >= 0) {
      document.getElementById(`search-result-${active}`)?.scrollIntoView?.({ block: 'nearest' })
    }
  })
</script>

<section class="search-panel" aria-label="Search" data-testid="search-panel">
  <div class="box">
    <input
      bind:this={input}
      bind:value={draft}
      type="search"
      role="combobox"
      aria-expanded={results.length > 0}
      aria-controls="search-results"
      aria-activedescendant={active >= 0 ? `search-result-${active}` : undefined}
      aria-label="Search all notes"
      aria-keyshortcuts="Control+Shift+F Meta+Shift+F"
      placeholder="Search all notes…"
      autocomplete="off"
      spellcheck="false"
      onkeydown={keydown}
      data-testid="search-panel-input"
    />
  </div>

  <div class="hints" data-testid="search-hints">
    {#each OPERATOR_HINTS as operator (operator.insert)}
      <button type="button" class="hint" title={operator.title} onclick={() => hint(operator)}>
        {operator.label}
      </button>
    {/each}
  </div>

  {#if term === ''}
    <p class="note" data-testid="search-empty">
      Type to search titles and bodies. Combine words with <code>path:</code>, <code>title:</code>,
      <code>"exact phrase"</code> and <code>-exclude</code>.
    </p>
  {:else if failure !== null}
    <p class="note error" role="alert" data-testid="search-error">{failure}</p>
  {:else if searching && results.length === 0}
    <p class="note" data-testid="search-loading">Searching…</p>
  {:else if results.length === 0}
    <p class="note" data-testid="search-none">No notes match "{term}".</p>
  {:else}
    <p class="count" aria-live="polite" data-testid="search-count">{resultSummary(results.length)}</p>
    <ul id="search-results" role="listbox" aria-label="Search results" data-testid="search-results">
      {#each results as note, index (note.ref)}
        <li
          id={`search-result-${index}`}
          role="option"
          aria-selected={index === active}
          class:active={index === active}
          class:open={note.ref === openRef}
        >
          <a
            href={routeHref({ name: 'note', ref: note.ref })}
            tabindex="-1"
            onclick={(event) => {
              if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return
              event.preventDefault()
              active = index
              open(note)
            }}
            data-testid="search-result"
          >
            <span class="title">{note.title}</span>
            {#if note.path !== ''}
              <span class="path">{note.path}</span>
            {/if}
            {#if note.context !== undefined && note.context.length > 0}
              <MatchLines lines={note.context} />
            {/if}
          </a>
        </li>
      {/each}
    </ul>
  {/if}
</section>

<style>
  .search-panel {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-height: 0;
    gap: var(--space-2);
    padding-top: var(--space-2);
  }

  .box {
    padding: 0 var(--space-2);
  }

  input {
    box-sizing: border-box;
    width: 100%;
    padding: 0.3rem 0.6rem;
    border: 1px solid var(--outline-variant);
    border-radius: var(--shape-xs);
    background: var(--surface);
    color: inherit;
    font: inherit;
    font-size: var(--ui-size-small);
  }

  input:focus-visible {
    border-color: var(--primary);
    outline: var(--focus-ring);
  }

  .hints {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-1);
    padding: 0 var(--space-2);
  }

  .hint {
    padding: 0.1rem 0.5rem;
    border: 1px solid var(--outline-variant);
    border-radius: var(--shape-full);
    background: transparent;
    color: var(--on-surface-variant);
    cursor: pointer;
    font-family: var(--mono);
    font-size: var(--type-label-medium-size);
  }

  .hint:hover {
    background: var(--layer-hover);
    color: var(--on-surface);
  }

  .hint:focus-visible {
    outline: var(--focus-ring);
  }

  .note,
  .count {
    margin: 0;
    padding: 0 var(--space-2);
    color: var(--on-surface-variant);
    font-size: var(--ui-size-smaller);
    line-height: 1.45;
  }

  .error {
    color: var(--error);
  }

  code {
    font-family: var(--mono);
  }

  ul {
    flex: 1;
    min-height: 0;
    margin: 0;
    padding: 0;
    overflow-y: auto;
    list-style: none;
  }

  li a {
    display: flex;
    flex-direction: column;
    gap: 1px;
    padding: var(--space-1) var(--space-2);
    border-left: 2px solid transparent;
    color: var(--on-surface);
    text-decoration: none;
  }

  li:hover a {
    background: var(--layer-hover);
  }

  li.open a {
    background: var(--secondary-container);
    color: var(--on-secondary-container);
  }

  li.active a {
    border-left-color: var(--primary);
    background: var(--layer-hover);
  }

  .title {
    overflow: hidden;
    font-size: var(--ui-size-small);
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .path {
    overflow: hidden;
    color: var(--on-surface-variant);
    font-family: var(--mono);
    font-size: var(--ui-size-smaller);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  /* KAY-209/KAY-188: touch targets on a phone, 44px. */
  @media (max-width: 599.98px) {
    input,
    .hint {
      min-height: 2.75rem;
    }

    .hint {
      padding-inline: 0.75rem;
    }
  }
</style>
