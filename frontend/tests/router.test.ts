/**
 * The router is a handful of routes and a hand-written parser, so it gets assertions rather than
 * trust.
 *
 * A router library would have arrived with its own test suite; the price of not adding one
 * (`lib/router.ts` explains why) is writing the tests it would have brought. The failure mode this
 * covers is quiet: a deep link that parses to `unknown` shows an empty pane rather than an error,
 * and `spa.py` has already returned a `200` for it.
 */

import { describe, expect, it } from 'vitest'

import { parseRoute, routeHref } from '../src/lib/router'

describe('parseRoute', () => {
  it('reads / as home', () => {
    expect(parseRoute('/')).toEqual({ name: 'home' })
    expect(parseRoute('')).toEqual({ name: 'home' })
  })

  it('reads /notes/NOTE-12 as that ref', () => {
    expect(parseRoute('/notes/NOTE-12')).toEqual({ name: 'note', ref: 'NOTE-12' })
  })

  it('reads /graph as the graph route (KAN-1050)', () => {
    expect(parseRoute('/graph')).toEqual({ name: 'graph' })
    expect(parseRoute('/graph/')).toEqual({ name: 'graph' })
  })

  it('does not let a note ref shadow /graph, or the reverse', () => {
    // `/notes/` already claims everything under it, and `/graph` is a sibling of `/notes`, not
    // under it — so neither grammar can accidentally swallow the other's path.
    expect(parseRoute('/notes/graph')).toEqual({ name: 'note', ref: 'graph' })
    expect(parseRoute('/graph/extra')).toEqual({ name: 'unknown', path: '/graph/extra' })
  })

  it('reads /tokens as the tokens route (KAN-1739)', () => {
    expect(parseRoute('/tokens')).toEqual({ name: 'tokens' })
    expect(parseRoute('/tokens/')).toEqual({ name: 'tokens' })
  })

  it('does not let a note ref shadow /tokens, or the reverse', () => {
    expect(parseRoute('/notes/tokens')).toEqual({ name: 'note', ref: 'tokens' })
    expect(parseRoute('/tokens/extra')).toEqual({ name: 'unknown', path: '/tokens/extra' })
  })

  it('reads /settings as the settings route (KAN-1815), and a note ref cannot shadow it', () => {
    expect(parseRoute('/settings')).toEqual({ name: 'settings' })
    expect(parseRoute('/notes/settings')).toEqual({ name: 'note', ref: 'settings' })
    expect(parseRoute('/settings/extra')).toEqual({ name: 'unknown', path: '/settings/extra' })
    expect(parseRoute('/settings/hotkeys')).toEqual({ name: 'settings', section: 'hotkeys' })
    expect(routeHref({ name: 'settings', section: 'about' })).toBe('/settings/about')
  })

  it('reads /pandan as the pandan-link route (ADR 0012, KAN-1741)', () => {
    expect(parseRoute('/pandan')).toEqual({ name: 'pandan' })
    expect(parseRoute('/pandan/')).toEqual({ name: 'pandan' })
  })

  it('does not let a note ref shadow /pandan, or the reverse', () => {
    expect(parseRoute('/notes/pandan')).toEqual({ name: 'note', ref: 'pandan' })
    expect(parseRoute('/pandan/extra')).toEqual({ name: 'unknown', path: '/pandan/extra' })
  })

  it('reads /device as the device-flow consent route (ADR 0013, KAN-1743)', () => {
    expect(parseRoute('/device')).toEqual({ name: 'device' })
    expect(parseRoute('/device/')).toEqual({ name: 'device' })
  })

  it('does not let a note ref shadow /device, or the reverse', () => {
    expect(parseRoute('/notes/device')).toEqual({ name: 'note', ref: 'device' })
    expect(parseRoute('/device/extra')).toEqual({ name: 'unknown', path: '/device/extra' })
  })

  it('strips ?user_code=... from /device the same way it strips any other query', () => {
    // `verification_uri_complete` carries the code as a query param; `DeviceApproval.svelte` reads
    // it from `location.search` itself rather than through the route (`router.ts`'s own docstring).
    expect(parseRoute('/device?user_code=WDJB-MJHT')).toEqual({ name: 'device' })
  })

  it('passes every spelling the backend accepts straight through', () => {
    // `app/api/refs.py` is the single place an identifier is parsed, and it takes all three. A
    // second grammar here would either reject something the API accepts or accept something it
    // rejects; both are bugs whose fix is deleting the copy.
    expect(parseRoute('/notes/note-12')).toEqual({ name: 'note', ref: 'note-12' })
    expect(parseRoute('/notes/12')).toEqual({ name: 'note', ref: '12' })
  })

  it('leaves a malformed ref for the backend to refuse', () => {
    // `#NOTE-12` is a documented `400` (ADR 0008). It only gets one if the client forwards it.
    expect(parseRoute('/notes/%23NOTE-12')).toEqual({ name: 'note', ref: '#NOTE-12' })
    expect(parseRoute('/notes/nonsense')).toEqual({ name: 'note', ref: 'nonsense' })
  })

  it('ignores the query and the fragment', () => {
    expect(parseRoute('/notes/NOTE-3?edit=1')).toEqual({ name: 'note', ref: 'NOTE-3' })
    expect(parseRoute('/notes/NOTE-3#heading')).toEqual({ name: 'note', ref: 'NOTE-3' })
    expect(parseRoute('/?x=1')).toEqual({ name: 'home' })
  })

  it('tolerates a trailing slash rather than routing it somewhere else', () => {
    expect(parseRoute('/notes/NOTE-3/')).toEqual({ name: 'note', ref: 'NOTE-3' })
  })

  it('names an unknown path instead of silently redirecting home', () => {
    // A stale or mistyped link should say what was asked for. Rewriting the URL to `/` loses the
    // evidence, and `spa.py` served a 200 for it, so nothing else will report it.
    expect(parseRoute('/nonesuch')).toEqual({ name: 'unknown', path: '/nonesuch' })
    expect(parseRoute('/notes')).toEqual({ name: 'unknown', path: '/notes' })
    expect(parseRoute('/notes/')).toEqual({ name: 'unknown', path: '/notes' })
    expect(parseRoute('/notes/NOTE-3/extra')).toEqual({
      name: 'unknown',
      path: '/notes/NOTE-3/extra',
    })
  })

  it('survives a malformed percent escape', () => {
    // `decodeURIComponent('%')` throws, and a thrown parse is a blank page.
    expect(() => parseRoute('/notes/%')).not.toThrow()
    expect(parseRoute('/notes/%')).toEqual({ name: 'note', ref: '%' })
  })
})

describe('routeHref', () => {
  it('round-trips every real route', () => {
    for (const path of [
      '/',
      '/notes/NOTE-12',
      '/notes/12',
      '/graph',
      '/tokens',
      '/pandan',
      '/settings',
      '/trash',
      '/workspaces',
      '/device',
    ]) {
      expect(routeHref(parseRoute(path))).toBe(path)
    }
  })

  it('encodes a ref as one segment', () => {
    // A `/` inside a ref must address a 404, not a different route.
    expect(routeHref({ name: 'note', ref: 'a/b' })).toBe('/notes/a%2Fb')
  })
})
