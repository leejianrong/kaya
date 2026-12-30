<script lang="ts">
  import { ApiError } from '../lib/api'
  import { fetchGraph } from '../lib/graph'
  import { linkCounts } from '../lib/graphModel'
  import { interceptClick, routeHref } from '../lib/router'
  import GraphCanvas from './GraphCanvas.svelte'
  import type { GraphEdge, GraphNode } from '../lib/types'
  import type { Container } from '../lib/workspaces'

  /**
   * KAN-1050's `/graph`: the caller's whole `note_link` graph, read-only, as an SVG diagram.
   *
   * **A route-level view, not a rail like `BacklinksPanel`.** It answers one question about the
   * whole corpus ("how does everything connect") rather than one question about the open note, so
   * it is `App.svelte`'s `main` content for `route.name === 'graph'`, the same slot `route.name ===
   * 'unknown'`'s notice occupies — not a fourth region beside it.
   *
   * **Fetch once per mount, lay out once per fetch, render.** There is no editing here and nothing
   * to keep in sync with an editor's keystrokes, so this component has none of `BacklinksPanel`'s
   * identity-guard machinery — that exists to stop a request per keystroke as a prop's *object*
   * identity changes under an unmoving ref, and this component takes no props that could do that.
   *
   * **No drag-to-reposition in this first cut.** `lib/layout.ts`'s positions are read straight into
   * the SVG on every layout; a person can navigate to a note by clicking it and nothing more.
   *
   * **Text interpolation only, never `{@html}`.** A node's `title` is prose someone wrote in a
   * different note — the same class of surface `BacklinksPanel`'s docstring calls out — and Svelte
   * escapes every `{…}` into a text node, which is the whole of this component's XSS posture.
   * `tests/no-html-injection.test.ts` asserts the absence structurally, over `src/`.
   */
  const {
    container,
    onexpired,
  }: {
    /** The container the switcher has chosen (KAY-175): the server returns only its graph. */
    container: Container
    /** The API refused the credential. Handed to `App.svelte`, which owns the credential
     *  lifecycle — see `BacklinksPanel.svelte`'s identical prop for the full argument. */
    onexpired: (reason: string) => void
  } = $props()

  let loading = $state(true)
  /** The last failure's prose, or `null`. The API's own message, used verbatim. */
  let failure: string | null = $state(null)
  let nodes: GraphNode[] = $state([])
  let edges: GraphEdge[] = $state([])

  const counts = $derived(linkCounts(nodes, edges))

  function label(node: GraphNode): string {
    return node.title === '' ? node.ref : node.title
  }

  /**
   * A failure, sorted the same way `BacklinksPanel.absorb` sorts one: a `401` is not this
   * component's to explain, because `App.svelte` owns the credential lifecycle.
   */
  function absorb(error: unknown): void {
    if (error instanceof ApiError && error.isUnauthenticated) {
      onexpired(error.message)
      return
    }
    failure = error instanceof Error ? error.message : 'Could not load the graph.'
  }

  /**
   * The component's one job: fetch the graph, once per mount and again when the container changes
   * (it reads `container` and nothing else). `live` stops a stale or unmounted request from
   * assigning a rune afterwards.
   */
  $effect(() => {
    let live = true
    loading = true
    fetchGraph({ workspace: container }).then(
      (graph) => {
        if (!live) {
          return
        }
        nodes = graph.nodes
        edges = graph.edges
        loading = false
      },
      (error: unknown) => {
        if (!live) {
          return
        }
        absorb(error)
        loading = false
      },
    )
    return () => {
      live = false
    }
  })
</script>

<section class="graph" aria-label="Note graph">
  <header>
    <h2>Graph</h2>
    {#if !loading && failure === null}
      <!-- A label on the nodes already on screen, not an aggregate over the payload — the same call
           `BacklinksPanel`'s count and `Sidebar`'s "no path" count already make (ADR 0004). -->
      <span class="count" data-testid="graph-count">{nodes.length}</span>
    {/if}
  </header>

  {#if loading}
    <p class="empty" data-testid="graph-loading">Loading…</p>
  {:else if failure !== null}
    <p class="notice" data-testid="graph-error">Could not load the graph: {failure}</p>
  {:else if nodes.length === 0}
    <p class="empty" data-testid="graph-empty">
      No notes yet. Create one from the sidebar to start the graph.
    </p>
  {:else}
    <GraphCanvas
      {nodes}
      {edges}
      label={`Graph of ${nodes.length} notes and ${edges.length} links`}
    />
    <!-- The text alternative to the drawing: every note with its link count, each a real link. -->
    <details class="as-list">
      <summary>List view</summary>
      <ul data-testid="graph-list">
        {#each nodes as node (node.ref)}
          <li>
            <a href={routeHref({ name: 'note', ref: node.ref })} onclick={(event) => interceptClick(event, `/notes/${node.ref}`)}>{label(node)}</a>
            <span class="links">{counts.get(node.ref) ?? 0} links</span>
          </li>
        {/each}
      </ul>
    </details>
  {/if}
</section>

<style>
  .graph {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    height: 100%;
    padding: var(--space-4);
  }

  header {
    display: flex;
    align-items: baseline;
    gap: 0.4rem;
  }

  h2 {
    margin: 0;
    color: var(--on-surface-variant);
    font-size: var(--type-label-medium-size);
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }

  .count {
    color: var(--on-surface-variant);
    font-family: var(--mono);
    font-size: var(--type-label-medium-size);
  }

  .empty {
    margin: 0;
    color: var(--on-surface-variant);
    font-size: 0.9rem;
  }

  /* Same shape as `EditorPane`/`PreviewPane`/`BacklinksPanel`'s failure notices, so a fourth
     surface reads as the same app rather than as a fourth design. */
  .notice {
    max-width: 34rem;
    margin: 0;
    padding: 0.75rem 1rem;
    border: 1px solid var(--outline-variant);
    border-left: 3px solid var(--primary);
    border-radius: var(--shape-md);
    font-size: var(--type-body-medium-size);
  }

  .as-list {
    flex: none;
    max-height: 30%;
    overflow-y: auto;
    color: var(--on-surface-variant);
    font-size: var(--type-body-medium-size);
  }

  .as-list summary {
    cursor: pointer;
  }

  .as-list ul {
    margin: var(--space-2) 0 0;
    padding: 0;
    list-style: none;
  }

  .as-list li {
    display: flex;
    gap: var(--space-2);
    padding: 2px 0;
  }

  .as-list a {
    color: var(--on-surface);
  }

  .links {
    font-family: var(--mono);
    font-size: var(--type-label-medium-size);
  }

  /* KAY-209/KAY-188: touch targets on a phone, 44px. */
  @media (max-width: 599.98px) {
    .as-list a {
      display: inline-flex;
      align-items: center;
      min-height: 2.75rem;
    }
  }
</style>
