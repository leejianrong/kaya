import { describe, expect, it } from 'vitest'

import {
  clampDepth,
  labelVisible,
  linkCounts,
  localSubgraph,
  neighbours,
  nodeRadius,
  pxToUnits,
} from '../src/lib/graphModel'
import type { GraphEdge, GraphNode } from '../src/lib/types'

const n = (ref: string): GraphNode => ({ ref, title: ref, path: '' })
const e = (source: string, target: string): GraphEdge => ({ source, target })

// 1 -> 2 -> 3 -> 4, and 5 alone
const NODES = ['NOTE-1', 'NOTE-2', 'NOTE-3', 'NOTE-4', 'NOTE-5'].map(n)
const EDGES = [e('NOTE-1', 'NOTE-2'), e('NOTE-2', 'NOTE-3'), e('NOTE-3', 'NOTE-4')]

describe('linkCounts and nodeRadius', () => {
  it('counts both directions and ignores edges to unknown notes', () => {
    const counts = linkCounts(NODES, [...EDGES, e('NOTE-1', 'NOTE-99')])
    expect(counts.get('NOTE-2')).toBe(2)
    expect(counts.get('NOTE-1')).toBe(1)
    expect(counts.get('NOTE-5')).toBe(0)
  })

  it('grows with links but is capped', () => {
    expect(nodeRadius(4)).toBeGreaterThan(nodeRadius(0))
    expect(nodeRadius(10_000)).toBe(10)
  })
})

describe('neighbours', () => {
  it('follows an edge either way', () => {
    expect([...neighbours(EDGES, 'NOTE-2')].sort()).toEqual(['NOTE-1', 'NOTE-3'])
  })
})

describe('localSubgraph', () => {
  it('walks one hop at depth 1, and records the hop count', () => {
    const sub = localSubgraph(NODES, EDGES, 'NOTE-2', 1)
    expect(sub.nodes.map((x) => x.ref)).toEqual(['NOTE-1', 'NOTE-2', 'NOTE-3'])
    expect(sub.edges).toHaveLength(2)
    expect(sub.depthOf.get('NOTE-2')).toBe(0)
    expect(sub.depthOf.get('NOTE-3')).toBe(1)
  })

  it('reaches further at depth 2 and clamps to 1-3', () => {
    expect(localSubgraph(NODES, EDGES, 'NOTE-1', 2).nodes).toHaveLength(3)
    expect(localSubgraph(NODES, EDGES, 'NOTE-1', 99).nodes).toHaveLength(4)
    expect(localSubgraph(NODES, EDGES, 'NOTE-1', 0).nodes).toHaveLength(2)
    expect(clampDepth(Number.NaN)).toBe(1)
  })

  it('keeps an isolated note as a one-node graph and an unknown note as empty', () => {
    expect(localSubgraph(NODES, EDGES, 'NOTE-5', 3).nodes).toHaveLength(1)
    expect(localSubgraph(NODES, EDGES, 'NOTE-404', 3).nodes).toHaveLength(0)
  })

  it('handles a cycle without looping', () => {
    const sub = localSubgraph(NODES, [...EDGES, e('NOTE-4', 'NOTE-1')], 'NOTE-1', 3)
    expect(sub.nodes).toHaveLength(4)
    expect(sub.edges).toHaveLength(4)
  })
})

describe('labels and scale', () => {
  it('shows a label when lit, zoomed in, or in a small graph', () => {
    expect(labelVisible(true, 1, 500)).toBe(true)
    expect(labelVisible(false, 2, 500)).toBe(true)
    expect(labelVisible(false, 1, 5)).toBe(true)
    expect(labelVisible(false, 1, 500)).toBe(false)
  })

  it('keeps a pixel size when the canvas is squeezed', () => {
    expect(pxToUnits(12, 900, 900, 1)).toBe(12)
    expect(pxToUnits(12, 450, 900, 1)).toBe(24)
    expect(pxToUnits(12, 450, 900, 2)).toBe(12)
    expect(pxToUnits(12, 0, 900, 1)).toBe(12)
  })
})

describe('fitBox', () => {
  it('frames the positions with padding, and keeps a minimum size', async () => {
    const { fitBox } = await import('../src/lib/graphModel')
    expect(fitBox([{ x: 0, y: 0 }, { x: 200, y: 100 }], 10)).toEqual({ x: -10, y: -10, width: 220, height: 120 })
    const one = fitBox([{ x: 50, y: 50 }], 10)
    expect(one).toEqual({ x: 0, y: 0, width: 100, height: 100 })
    expect(fitBox([], 10).width).toBe(100)
  })
})
