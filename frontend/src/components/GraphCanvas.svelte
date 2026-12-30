<script lang="ts">
  import {
    clampZoom,
    fitBox,
    labelVisible,
    linkCounts,
    neighbours,
    nodeRadius,
    pxToUnits,
  } from '../lib/graphModel'
  import { layoutGraph, type Position } from '../lib/layout'
  import { interceptClick, routeHref } from '../lib/router'
  import type { GraphEdge, GraphNode } from '../lib/types'

  /**
   * The drawing shared by the graph view and the local graph panel (KAY-206): small round nodes
   * sized by link count, muted edges, the active node and its neighbours in the accent colour, a
   * label on the lit nodes (and on every node once zoomed in or when the graph is small).
   *
   * Every label is always in the DOM, only its opacity changes, so each node link keeps its
   * accessible name and a keyboard focus lights it exactly as a hover does. Text interpolation
   * only, never `{@html}`: a title is prose from another note (`tests/no-html-injection.test.ts`).
   * Node and label sizes are pixel sizes converted to SVG units, so a phone-width canvas does not
   * shrink them to nothing.
   */
  const {
    nodes,
    edges,
    center = null,
    width = 900,
    height = 640,
    testid = 'graph-canvas',
    label,
  }: {
    nodes: GraphNode[]
    edges: GraphEdge[]
    /** The note the graph is about: lit when nothing is hovered or focused. */
    center?: string | null
    width?: number
    height?: number
    testid?: string
    label: string
  } = $props()

  const positions: Map<string, Position> = $derived(layoutGraph(nodes, edges, { width, height }))
  const counts = $derived(linkCounts(nodes, edges))

  let zoom = $state(1)
  let panX = $state(0)
  let panY = $state(0)
  let rendered = $state(0)
  let svg: SVGSVGElement | null = $state(null)

  // Rendered width in px, for converting pixel sizes to SVG units. Guarded: jsdom has no observer.
  $effect(() => {
    if (svg === null || typeof ResizeObserver === 'undefined') {
      return
    }
    const element = svg
    const observer = new ResizeObserver(() => (rendered = element.clientWidth))
    observer.observe(element)
    rendered = element.clientWidth
    return () => observer.disconnect()
  })
  let pointed: string | null = $state(null)

  const active = $derived(pointed ?? center)
  const lit = $derived(active === null ? new Set<string>() : neighbours(edges, active).add(active))

  const frame = $derived(fitBox(positions.values(), 60))
  const viewWidth = $derived(frame.width / zoom)
  const viewHeight = $derived(frame.height / zoom)
  const viewBox = $derived(
    `${frame.x + (frame.width - viewWidth) / 2 + panX} ${frame.y + (frame.height - viewHeight) / 2 + panY} ${viewWidth} ${viewHeight}`,
  )
  const unit = (px: number): number => pxToUnits(px, rendered, frame.width, zoom)

  function at(ref: string): Position {
    return positions.get(ref) ?? { x: width / 2, y: height / 2 }
  }

  function title(node: GraphNode): string {
    return node.title === '' ? node.ref : node.title
  }

  function zoomBy(factor: number): void {
    zoom = clampZoom(zoom * factor)
  }

  function reset(): void {
    zoom = 1
    panX = 0
    panY = 0
  }

  // Drag on the empty canvas pans; a drag that starts on a node link is left to the link.
  let drag: { x: number; y: number } | null = null

  function onPointerDown(event: PointerEvent): void {
    if (event.target !== event.currentTarget) {
      return
    }
    drag = { x: event.clientX, y: event.clientY }
    ;(event.currentTarget as Element).setPointerCapture(event.pointerId)
  }

  function onPointerMove(event: PointerEvent): void {
    if (drag === null || rendered <= 0) {
      return
    }
    const scale = viewWidth / rendered
    panX -= (event.clientX - drag.x) * scale
    panY -= (event.clientY - drag.y) * scale
    drag = { x: event.clientX, y: event.clientY }
  }
</script>

<div class="wrap">
  <svg
    class="canvas"
    {viewBox}
    role="img"
    aria-label={label}
    data-testid={testid}
    bind:this={svg}
    onpointerdown={onPointerDown}
    onpointermove={onPointerMove}
    onpointerup={() => (drag = null)}
    onpointercancel={() => (drag = null)}
  >
    <!-- Edges first, so every line sits under the nodes it connects. -->
    {#each edges as edge (`${edge.source}→${edge.target}`)}
      {@const from = at(edge.source)}
      {@const to = at(edge.target)}
      <line
        class="edge"
        class:lit={active !== null && (edge.source === active || edge.target === active)}
        x1={from.x}
        y1={from.y}
        x2={to.x}
        y2={to.y}
        stroke-width={unit(1)}
      />
    {/each}
    {#each nodes as node (node.ref)}
      {@const p = at(node.ref)}
      {@const r = unit(nodeRadius(counts.get(node.ref) ?? 0))}
      <!-- A real `href`, so a modified click still opens the note; `interceptClick` routes an
           ordinary one through `navigate()` and its unsaved-editor guard. The accessible name is
           the `<text>` below, so a hostile title never passes through an attribute. -->
      <a
        href={routeHref({ name: 'note', ref: node.ref })}
        onclick={(event) => interceptClick(event, `/notes/${node.ref}`)}
        onpointerenter={() => (pointed = node.ref)}
        onpointerleave={() => (pointed = null)}
        onfocus={() => (pointed = node.ref)}
        onblur={() => (pointed = null)}
        class:lit={lit.has(node.ref)}
        class:focus={node.ref === active}
        class:center={node.ref === center}
        data-testid="graph-node"
      >
        <circle class="node-circle" cx={p.x} cy={p.y} {r} />
        <text
          class="node-label"
          class:show={labelVisible(lit.has(node.ref), zoom, nodes.length)}
          x={p.x}
          y={p.y + r + unit(12)}
          text-anchor="middle"
          font-size={unit(12)}>{title(node)}</text
        >
      </a>
    {/each}
  </svg>
  <div class="zoom" role="group" aria-label="Zoom">
    <button type="button" aria-label="Zoom in" onclick={() => zoomBy(1.25)}>+</button>
    <button type="button" aria-label="Zoom out" onclick={() => zoomBy(0.8)}>&minus;</button>
    <button type="button" aria-label="Reset view" onclick={reset}>&#x21BA;</button>
  </div>
</div>

<style>
  .wrap {
    position: relative;
    flex: 1;
    min-height: 0;
  }

  .canvas {
    width: 100%;
    height: 100%;
    background: var(--surface);
    cursor: grab;
    touch-action: none;
  }

  .edge {
    stroke: var(--outline-variant);
  }

  .edge.lit {
    stroke: var(--primary);
  }

  .node-circle {
    fill: var(--outline);
  }

  a {
    outline: none;
  }

  a.lit .node-circle {
    fill: color-mix(in srgb, var(--primary) 55%, var(--outline));
  }

  a.focus .node-circle,
  a.center .node-circle {
    fill: var(--primary);
  }

  a:focus-visible .node-circle {
    stroke: var(--primary);
    stroke-width: 3;
    paint-order: stroke;
  }

  .node-label {
    fill: var(--on-surface-variant);
    opacity: 0;
    pointer-events: none;
    /* A surface-coloured halo keeps a label readable where an edge runs through it. */
    paint-order: stroke;
    stroke: var(--surface);
    stroke-width: 3px;
    stroke-linejoin: round;
  }

  .node-label.show {
    opacity: 1;
    pointer-events: auto;
  }

  a.lit .node-label {
    fill: var(--on-surface);
  }

  .zoom {
    position: absolute;
    right: var(--space-2);
    bottom: var(--space-2);
    display: flex;
    gap: var(--space-1);
  }

  .zoom button {
    width: 2rem;
    height: 2rem;
    border: 1px solid var(--outline-variant);
    border-radius: var(--shape-sm);
    background: var(--surface-container);
    color: var(--on-surface-variant);
    cursor: pointer;
    font: inherit;
  }

  .zoom button:hover {
    color: var(--on-surface);
  }

  /* KAY-209/KAY-188: touch targets on a phone, 44px. */
  @media (max-width: 599.98px) {
    .zoom button {
      width: 2.75rem;
      height: 2.75rem;
    }
  }
</style>
