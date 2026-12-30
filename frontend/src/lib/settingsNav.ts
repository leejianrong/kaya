/**
 * The Settings view's structure (KAY-207): a left list of categories and a content pane, the
 * pattern Obsidian's settings window uses. Pure, so which screen shows is tested without a browser.
 *
 * Five categories are panes of `/settings/:section`. Three are pages that already had their own
 * route (`/workspaces`, `/tokens`, `/pandan`, unchanged) and are listed here so the list can reach
 * them; `Settings.svelte` owns the panes and `SettingsLayout.svelte` wraps all eight in one frame.
 */

import type { Route } from './router'
import type { WindowClass } from './windowClass'

/** The panes served by `/settings/:section`. Closed, so the router and the list cannot drift. */
export const SETTINGS_SECTIONS = ['editor', 'appearance', 'files', 'hotkeys', 'about'] as const
export type SettingsSection = (typeof SETTINGS_SECTIONS)[number]

export type SettingsCategoryId = SettingsSection | 'workspaces' | 'tokens' | 'pandan'

export interface SettingsCategory {
  id: SettingsCategoryId
  label: string
  href: string
  /** The heading it sits under in the list. */
  group: 'Options' | 'Account'
}

export const SETTINGS_CATEGORIES: readonly SettingsCategory[] = [
  { id: 'editor', label: 'Editor', href: '/settings/editor', group: 'Options' },
  { id: 'appearance', label: 'Appearance', href: '/settings/appearance', group: 'Options' },
  { id: 'files', label: 'Files & links', href: '/settings/files', group: 'Options' },
  { id: 'hotkeys', label: 'Hotkeys', href: '/settings/hotkeys', group: 'Options' },
  { id: 'workspaces', label: 'Workspaces', href: '/workspaces', group: 'Account' },
  { id: 'tokens', label: 'Access tokens', href: '/tokens', group: 'Account' },
  { id: 'pandan', label: 'Pandan link', href: '/pandan', group: 'Account' },
  { id: 'about', label: 'About', href: '/settings/about', group: 'Account' },
]

/** Whether a route is somewhere inside Settings. */
export function inSettings(route: Route): boolean {
  return (
    route.name === 'settings' ||
    route.name === 'tokens' ||
    route.name === 'pandan' ||
    route.name === 'workspaces'
  )
}

/** The pane `/settings` itself opens where both columns show. */
export const DEFAULT_SECTION: SettingsSection = 'editor'

/**
 * The category a route belongs to, or `null` for the compact list screen (bare `/settings`, where
 * nothing has been picked yet).
 */
export function activeCategory(route: Route, windowClass: WindowClass): SettingsCategoryId | null {
  switch (route.name) {
    case 'settings':
      return route.section ?? (windowClass === 'compact' ? null : DEFAULT_SECTION)
    case 'workspaces':
    case 'tokens':
    case 'pandan':
      return route.name
    default:
      return null
  }
}

/**
 * Which columns render. Medium and expanded show both; compact drills in, so bare `/settings` is
 * the list alone and every category is the detail alone (with a back button to the list).
 */
export type SettingsScreen = 'both' | 'list' | 'detail'

export function settingsScreen(windowClass: WindowClass, route: Route): SettingsScreen {
  if (windowClass !== 'compact') {
    return 'both'
  }
  return route.name === 'settings' && route.section === undefined ? 'list' : 'detail'
}

/** A keyboard shortcut the app already has. Read-only: kaya has no rebinding. */
export interface Hotkey {
  action: string
  keys: readonly string[]
  where: string
}

export const HOTKEYS: readonly Hotkey[] = [
  { action: 'Show or hide the note list', keys: ['Ctrl/Cmd', 'B'], where: 'Anywhere' },
  { action: 'New note in the current folder', keys: ['N'], where: 'Note list focused' },
  { action: 'Rename the selected note or folder', keys: ['F2'], where: 'Note list focused' },
  { action: 'Open the row menu', keys: ['Shift', 'F10'], where: 'Note list focused' },
  { action: 'Move on from the title into the body', keys: ['Enter'], where: 'Note title' },
  { action: 'Resize a side panel', keys: ['Left', 'Right'], where: 'Panel handle focused' },
  { action: 'Resize in larger steps', keys: ['Shift', 'Left', 'Right'], where: 'Panel handle focused' },
  { action: 'Close a menu, dialog or sheet', keys: ['Esc'], where: 'When one is open' },
]
