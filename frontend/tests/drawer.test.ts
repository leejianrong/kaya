/** KAY-209: the pure parts of the phone's left drawer. */
import { describe, expect, it } from 'vitest'

import {
  DRAWER_SWIPE_PX,
  DRAWER_SWITCH,
  DRAWER_WIDTH_PX,
  drawerOpenOnRoute,
  swipeClosesDrawer,
} from '../src/lib/drawer'

describe('swipeClosesDrawer', () => {
  it('closes on a long leftward drag', () => {
    expect(swipeClosesDrawer(-DRAWER_SWIPE_PX, 0)).toBe(true)
    expect(swipeClosesDrawer(-200, 40)).toBe(true)
  })

  it('does not close on a short drag, a rightward drag or a tap', () => {
    expect(swipeClosesDrawer(-(DRAWER_SWIPE_PX - 1), 0)).toBe(false)
    expect(swipeClosesDrawer(120, 0)).toBe(false)
    expect(swipeClosesDrawer(0, 0)).toBe(false)
  })

  it('does not close on a mostly vertical drag: that is the list scrolling', () => {
    expect(swipeClosesDrawer(-80, 200)).toBe(false)
    expect(swipeClosesDrawer(-80, 70)).toBe(false)
  })
})

describe('drawerOpenOnRoute', () => {
  it('is open on home only, where there is no note to look at', () => {
    expect(drawerOpenOnRoute({ name: 'home' })).toBe(true)
    for (const route of [
      { name: 'note', ref: 'NOTE-1' },
      { name: 'graph' },
      { name: 'settings', section: null },
      { name: 'tokens' },
    ] as const) {
      expect(drawerOpenOnRoute(route as never)).toBe(false)
    }
  })
})

describe('the drawer switcher', () => {
  it('keeps every destination the bottom bar had, plus Search', () => {
    expect(DRAWER_SWITCH.map((d) => d.label)).toEqual(['Files', 'Search', 'Graph'])
  })

  it('is the width the reference measured', () => {
    expect(DRAWER_WIDTH_PX).toBe(328)
  })
})
