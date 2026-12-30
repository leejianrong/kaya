<script lang="ts">
  import { untrack } from 'svelte'

  import { ApiError, apiRequest } from '../lib/api'
  import { clampDepth, localSubgraph, MAX_DEPTH, MIN_DEPTH } from '../lib/graphModel'
  import type { GraphRead, Note } from '../lib/types'
  import GraphCanvas from './GraphCanvas.svelte'

  /**
   * KAY-206's local graph: the open note, the notes it links to and those that link to it, out to a
   * depth of 1-3 hops. It fetches its own container's graph (`?workspace_id=`, so a workspace note
   * sees workspace links and a personal note personal ones) and cuts the neighbourhood out in
   * `lib/graphModel.ts`. A refetch happens when the note changes or is saved, not per keystroke:
   * `updated_at` moves only on a save.
   */
  const {
    note,
    onexpired,
  }: {
    note: Note | null
    onexpired: (reason: string) => void
  } = $props()

  let depth = $state(1)
  let graph = $state<GraphRead | null>(null)
  let failure: string | null = $state(null)

  const sub = $derived(
    graph !== null && note !== null ? localSubgraph(graph.nodes, graph.edges, note.ref, depth) : null,
  )

  $effect(() => {
    const ref = note?.ref ?? null
    const container = note?.workspace_id ?? 'personal'
    void note?.updated_at
    if (ref === null) {
      untrack(() => (graph = null))
      return
    }
    const controller = new AbortController()
    apiRequest<GraphRead>(`graph?workspace_id=${container}`, { signal: controller.signal }).then(
      (answer) => {
        graph = answer
        failure = null
      },
      (error: unknown) => {
        if (controller.signal.aborted) {
          return
        }
        if (error instanceof ApiError && error.isUnauthenticated) {
          onexpired(error.message)
          return
        }
        failure = error instanceof Error ? error.message : 'Could not load the graph.'
      },
    )
    return () => controller.abort()
  })
</script>

<aside class="local" aria-label="Local graph">
  {#if note === null}
    <p class="empty" data-testid="local-graph-empty">Open a note to see its neighbourhood.</p>
  {:else if failure !== null}
    <p class="empty" data-testid="local-graph-error">Could not load the graph: {failure}</p>
  {:else if sub === null}
    <p class="empty" data-testid="local-graph-loading">Loading…</p>
  {:else}
    <div class="depth">
      <label for="local-graph-depth">Depth</label>
      <input
        id="local-graph-depth"
        type="range"
        min={MIN_DEPTH}
        max={MAX_DEPTH}
        step="1"
        value={depth}
        oninput={(event) => (depth = clampDepth(Number(event.currentTarget.value)))}
        data-testid="local-graph-depth"
      />
      <output for="local-graph-depth" data-testid="local-graph-depth-value">{depth}</output>
    </div>
    <GraphCanvas
      nodes={sub.nodes}
      edges={sub.edges}
      center={note.ref}
      width={300}
      height={300}
      testid="local-graph-canvas"
      label={`Local graph of ${note.ref}: ${sub.nodes.length} notes within ${depth} links`}
    />
    <p class="count" data-testid="local-graph-count">
      {sub.nodes.length - 1} linked {sub.nodes.length === 2 ? 'note' : 'notes'}
    </p>
  {/if}
</aside>

<style>
  .local {
    display: flex;
    flex-direction: column;
    height: 100%;
    min-height: 16rem;
    padding: var(--space-3) var(--space-3) 2.5rem;
    gap: var(--space-2);
  }

  .empty,
  .count {
    margin: 0;
    color: var(--on-surface-variant);
    font-size: var(--type-body-small-size);
  }

  .depth {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    color: var(--on-surface-variant);
    font-size: var(--type-label-medium-size);
  }

  .depth input {
    flex: 1;
    accent-color: var(--primary);
  }

  .depth output {
    font-family: var(--mono);
  }
</style>
