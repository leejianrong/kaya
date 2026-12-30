import { describe, expect, it } from 'vitest'

import { parseRoute } from '../src/lib/router'
import {
  HOTKEYS,
  SETTINGS_CATEGORIES,
  SETTINGS_SECTIONS,
  activeCategory,
  inSettings,
  settingsScreen,
} from '../src/lib/settingsNav'

describe('settingsNav', () => {
  it('has a category for every section and every existing settings route, each with a real href', () => {
    const ids = SETTINGS_CATEGORIES.map((c) => c.id)
    for (const section of SETTINGS_SECTIONS) {
      expect(ids).toContain(section)
    }
    for (const route of ['workspaces', 'tokens', 'pandan']) {
      expect(ids).toContain(route)
    }
    for (const category of SETTINGS_CATEGORIES) {
      expect(parseRoute(category.href).name).not.toBe('unknown')
    }
  })

  it('treats only the settings routes as inside Settings', () => {
    expect(inSettings(parseRoute('/tokens'))).toBe(true)
    expect(inSettings(parseRoute('/settings/about'))).toBe(true)
    expect(inSettings(parseRoute('/trash'))).toBe(false)
  })

  it('drills in on compact and shows both columns otherwise', () => {
    expect(settingsScreen('compact', parseRoute('/settings'))).toBe('list')
    expect(settingsScreen('compact', parseRoute('/settings/editor'))).toBe('detail')
    expect(settingsScreen('compact', parseRoute('/pandan'))).toBe('detail')
    expect(settingsScreen('medium', parseRoute('/settings'))).toBe('both')
    expect(settingsScreen('expanded', parseRoute('/tokens'))).toBe('both')
  })

  it('opens Editor on bare /settings except on compact, where nothing is picked', () => {
    expect(activeCategory(parseRoute('/settings'), 'expanded')).toBe('editor')
    expect(activeCategory(parseRoute('/settings'), 'compact')).toBeNull()
    expect(activeCategory(parseRoute('/workspaces'), 'compact')).toBe('workspaces')
  })

  it('lists hotkeys with at least one key each', () => {
    for (const hotkey of HOTKEYS) {
      expect(hotkey.keys.length).toBeGreaterThan(0)
    }
  })
})
