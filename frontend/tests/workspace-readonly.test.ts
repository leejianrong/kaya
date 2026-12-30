// @vitest-environment jsdom
/**
 * KAY-175: a viewer's (READ) screen has no edit affordance at all. The server refuses the writes
 * either way (ADR 0017); this is about not offering them.
 */
import { EditorView } from '@codemirror/view'
import { flushSync, mount, unmount } from 'svelte'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import EditorPane from '../src/components/EditorPane.svelte'
import Sidebar from '../src/components/Sidebar.svelte'
import * as auth from '../src/lib/auth'
import type { Note } from '../src/lib/types'
import { editorArrived } from './editor-arrival'
import { FAKE_TOKEN } from './token'

const note: Note = {
  ref: 'NOTE-1',
  id: 1,
  title: 'Shared plan',
  body: '# Plan\n',
  path: 'plans/a.md',
  created_at: '2026-10-01T00:00:00+00:00',
  updated_at: '2026-10-01T00:00:00.123456+00:00',
  workspace_id: 3,
}

let host: HTMLDivElement
const mounted: unknown[] = []

beforeEach(() => {
  host = document.createElement('div')
  document.body.append(host)
  auth.setToken(FAKE_TOKEN)
})

afterEach(() => {
  for (const instance of mounted.splice(0)) {
    unmount(instance as never)
  }
  host.remove()
  auth.clearToken()
})

const has = (testid: string): boolean => host.querySelector(`[data-testid="${testid}"]`) !== null

describe('the note list', () => {
  const render = (canWrite: boolean) => {
    mounted.push(
      mount(Sidebar, {
        target: host,
        props: { notes: [note], route: { name: 'home' }, loading: false, canWrite },
      }),
    )
    flushSync()
  }

  it('offers create, folder and row actions to a writer', () => {
    render(true)
    expect(has('new-note-button')).toBe(true)
    expect(has('new-folder-button')).toBe(true)
    expect(has('row-menu-button')).toBe(true)
  })

  it('removes them for a viewer, and keeps search and the notes', () => {
    render(false)
    expect(has('new-note-button')).toBe(false)
    expect(has('new-folder-button')).toBe(false)
    expect(has('row-menu-button')).toBe(false)
    expect(has('search-input')).toBe(true)
    expect(host.textContent).toContain('Shared plan')
    expect(host.querySelector('[data-row="note"]')?.getAttribute('draggable')).toBe('false')
  })
})

describe('the editor pane', () => {
  async function open(readonly: boolean): Promise<void> {
    mounted.push(mount(EditorPane, { target: host, props: { note, error: null, readonly, workspaceName: 'Design' } }))
    flushSync()
    await editorArrived(host)
  }

  it('is a normal editor for a writer', async () => {
    await open(false)
    expect(has('delete-button')).toBe(true)
    expect(has('readonly-notice')).toBe(false)
    expect(host.querySelector<HTMLInputElement>('[data-testid="title-input"]')!.readOnly).toBe(false)
    expect(EditorView.findFromDOM(host.querySelector('.cm-editor')!)!.state.facet(EditorView.editable)).toBe(true)
  })

  it('cannot be edited, saved or deleted by a viewer', async () => {
    await open(true)
    expect(has('delete-button')).toBe(false)
    expect(has('readonly-notice')).toBe(true)
    expect(host.querySelector<HTMLInputElement>('[data-testid="title-input"]')!.readOnly).toBe(true)
    expect(host.querySelector<HTMLInputElement>('[data-testid="path-input"]')!.readOnly).toBe(true)
    expect(host.querySelector('.bar')).toBeNull()
    expect(EditorView.findFromDOM(host.querySelector('.cm-editor')!)!.state.facet(EditorView.editable)).toBe(false)
  })

  it('names the workspace in the badge', async () => {
    await open(true)
    expect(host.querySelector('[data-testid="workspace-badge"]')?.textContent?.trim()).toBe('Design')
  })
})
