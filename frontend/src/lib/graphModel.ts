/**
 * Pure helpers behind the graph view and the local graph panel (KAY-206): link counts, node size,
 * which nodes are lit, when a label shows, and the depth-limited neighbourhood of one note. No DOM,
 * no fetch; `lib/layout.ts` still owns positions.
 */

import type { Position } from './layout'
import type { GraphEdge, GraphNode } from './types'

export const MIN_DEPTH = 1
export const MAX_DEPTH = 3
export const MIN_ZOOM = 0.5
export const MAX_ZOOM = 4
/** At or past this zoom every label shows; below it only the lit nodes' labels do. */
export const LABEL_ZOOM = 1.4
/** A graph this small is legible with every label up, so it needs no zoom to read. */
export const LABEL_ALL_BELOW = 13

/** Links touching each node, both directions. An edge naming an unknown ref is ignored. */
export function linkCounts(
  nodes: readonly GraphNode[],
  edges: readonly GraphEdge[],
): Map<string, number> {
  const counts = new Map(nodes.map((node) => [node.ref, 0]))
  for (const { source, target } of edges) {
    if (counts.has(source) && counts.has(target)) {
      counts.set(source, counts.get(source)! + 1)
      counts.set(target, counts.get(target)! + 1)
    }
  }
  return counts
}

/** Node radius in screen pixels: small, growing with the square root of its link count. */
export function nodeRadius(links: number): number {
  return Math.min(10, 3.5 + 1.6 * Math.sqrt(Math.max(0, links)))
}

/** The refs one link away from `ref`, either direction. */
export function neighbours(edges: readonly GraphEdge[], ref: string): Set<string> {
  const found = new Set<string>()
  for (const { source, target } of edges) {
    if (source === ref) {
      found.add(target)
    } else if (target === ref) {
      found.add(source)
    }
  }
  return found
}

export function clampDepth(depth: number): number {
  return Math.min(MAX_DEPTH, Math.max(MIN_DEPTH, Math.round(depth) || MIN_DEPTH))
}

export function clampZoom(zoom: number): number {
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, zoom))
}

/** Whether a node's label is drawn: always when lit, otherwise once zoomed in or the graph is small. */
export function labelVisible(lit: boolean, zoom: number, nodeCount: number): boolean {
  return lit || zoom >= LABEL_ZOOM || nodeCount < LABEL_ALL_BELOW
}

/**
 * Convert a size in screen pixels to SVG user units, so text and nodes keep their pixel size
 * whatever the viewBox is scaled to (a 900-unit canvas squeezed into a phone would otherwise
 * render 12px labels at 4px).
 */
export function pxToUnits(px: number, renderedWidth: number, viewWidth: number, zoom: number): number {
  if (renderedWidth <= 0) {
    return px
  }
  return (px * viewWidth) / (renderedWidth * zoom)
}

export interface Subgraph {
  nodes: GraphNode[]
  edges: GraphEdge[]
  /** Hops from the centre, per ref. */
  depthOf: Map<string, number>
}

/**
 * The notes within `depth` links of `center` (clamped 1-3, links followed both ways) and every edge
 * between two of them. An unknown centre gives an empty subgraph.
 */
export function localSubgraph(
  nodes: readonly GraphNode[],
  edges: readonly GraphEdge[],
  center: string,
  depth: number,
): Subgraph {
  const byRef = new Map(nodes.map((node) => [node.ref, node]))
  const depthOf = new Map<string, number>()
  if (!byRef.has(center)) {
    return { nodes: [], edges: [], depthOf }
  }
  const limit = clampDepth(depth)
  depthOf.set(center, 0)
  let frontier = [center]
  for (let hop = 1; hop <= limit; hop++) {
    const next: string[] = []
    for (const ref of frontier) {
      for (const other of neighbours(edges, ref)) {
        if (byRef.has(other) && !depthOf.has(other)) {
          depthOf.set(other, hop)
          next.push(other)
        }
      }
    }
    frontier = next
  }
  return {
    nodes: nodes.filter((node) => depthOf.has(node.ref)),
    edges: edges.filter((edge) => depthOf.has(edge.source) && depthOf.has(edge.target)),
    depthOf,
  }
}

export interface Box {
  x: number
  y: number
  width: number
  height: number
}

/**
 * The box that just holds every position plus `pad` units all round, never smaller than `min` on
 * either side (a single node still gets a sensible frame). The layout is not clamped to its canvas,
 * so the view frames what was actually laid out.
 */
export function fitBox(positions: Iterable<Position>, pad: number, min = 100): Box {
  let x0 = Infinity
  let y0 = Infinity
  let x1 = -Infinity
  let y1 = -Infinity
  for (const { x, y } of positions) {
    x0 = Math.min(x0, x)
    y0 = Math.min(y0, y)
    x1 = Math.max(x1, x)
    y1 = Math.max(y1, y)
  }
  if (x0 === Infinity) {
    return { x: 0, y: 0, width: min, height: min }
  }
  const width = Math.max(min, x1 - x0 + 2 * pad)
  const height = Math.max(min, y1 - y0 + 2 * pad)
  return { x: (x0 + x1) / 2 - width / 2, y: (y0 + y1) / 2 - height / 2, width, height }
}
