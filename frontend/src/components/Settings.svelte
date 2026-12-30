<!--
  KAN-1815: the Settings pane, `/settings/:section`. KAY-207 reorganised it into the Obsidian pattern:
  `SettingsLayout.svelte` supplies the category list, this file renders one category's grouped rows
  (`SettingRow`) for the five categories that live here. Workspaces, Access tokens and Pandan link
  are their own routes and components, reached from the same list.

  - Editor: "Format on save" (account-level, `/api/v1/preferences`), and
  - Appearance: "Full-width reading" (per browser, `localStorage` via `lib/preferences.ts`; KAN-1997).
    There is no theme switch: colours follow `prefers-color-scheme`.
  - Files & links: Trash. Hotkeys: the shortcuts the app has (read-only). About: the pandan board
    link, shown only when the operator configured one (`resolvePandanHref`).

  **The help text is a promise about scope, and it is load-bearing**: format-on-save governs saves
  made from this browser app only. The CLI and MCP never format implicitly. Anything that changes
  that must change the text in the same PR.

  Nested inside `App.svelte`'s `authed` branch: reaching it already means holding a working
  credential. The format checkbox is written optimistically and put back if the write fails, with
  the reason shown: a toggle that reads "off" while the server still says "on" would make the next
  save format a note the user believes it won't.
-->
<script lang="ts">
  import { ApiError } from '../lib/api'
  import {
    DEFAULT_FORMAT_ON_SAVE,
    fetchPreferences,
    readFullWidthReading,
    rememberFormatOnSave,
    updatePreferences,
    writeFullWidthReading,
  } from '../lib/preferences'
  import { resolvePandanHref } from '../lib/meta'
  import { interceptClick } from '../lib/router'
  import { HOTKEYS, type SettingsSection } from '../lib/settingsNav'
  import SettingRow from './SettingRow.svelte'

  let { section = 'editor' }: { section?: SettingsSection } = $props()

  type Phase = 'loading' | 'ready'

  let phase: Phase = $state('loading')
  let formatOnSave: boolean = $state(DEFAULT_FORMAT_ON_SAVE)
  let problem: string | null = $state(null)
  let busy = $state(false)

  $effect(() => {
    const abort = new AbortController()
    fetchPreferences({ signal: abort.signal })
      .then((read) => {
        if (abort.signal.aborted) {
          return
        }
        formatOnSave = read.format_on_save
        rememberFormatOnSave(read.format_on_save)
        phase = 'ready'
      })
      .catch((error: unknown) => {
        if (!abort.signal.aborted) {
          problem = describe(error)
          phase = 'ready'
        }
      })
    return () => abort.abort()
  })

  async function toggle(event: Event): Promise<void> {
    const next = (event.currentTarget as HTMLInputElement).checked
    const previous = formatOnSave
    formatOnSave = next
    problem = null
    busy = true
    try {
      const stored = await updatePreferences({ format_on_save: next })
      formatOnSave = stored.format_on_save
      rememberFormatOnSave(stored.format_on_save)
    } catch (error) {
      formatOnSave = previous
      problem = describe(error)
    } finally {
      busy = false
    }
  }

  let fullWidthReading: boolean = $state(readFullWidthReading())

  function toggleFullWidth(event: Event): void {
    fullWidthReading = (event.currentTarget as HTMLInputElement).checked
    writeFullWidthReading(fullWidthReading)
  }

  let pandanHref: string | null = $state(null)

  $effect(() => {
    const abort = new AbortController()
    resolvePandanHref({ signal: abort.signal }).then((resolved) => (pandanHref = resolved))
    return () => abort.abort()
  })

  function describe(error: unknown): string {
    if (error instanceof ApiError) {
      return error.message
    }
    return error instanceof Error ? error.message : 'Something went wrong.'
  }
</script>

<section class="settings" data-testid="settings-page" data-section={section}>
  {#if section === 'editor'}
    <h1>Editor</h1>
    <h2>Saving</h2>
    <div class="group">
      {#if phase === 'loading'}
        <p class="loading">Loading your settings…</p>
      {:else}
        <SettingRow
          title="Format on save"
          labelFor="format-on-save"
          helpId="format-on-save-help"
          description="Tidies a note's markdown (spacing, list markers, table alignment) when you save it from this browser app. It applies to browser saves only: the CLI and MCP never format implicitly. When off, your text is stored exactly as typed."
        >
          <input
            id="format-on-save"
            type="checkbox"
            checked={formatOnSave}
            disabled={busy}
            onchange={toggle}
            data-testid="format-on-save"
          />
        </SettingRow>
      {/if}
    </div>
  {:else if section === 'appearance'}
    <h1>Appearance</h1>
    <h2>Reading</h2>
    <div class="group">
      <!-- KAN-1997: a per-browser choice (`localStorage`), so it needs no load and is always shown. -->
      <SettingRow
        title="Full-width reading"
        labelFor="full-width-reading"
        helpId="full-width-reading-help"
        description="Read mode keeps text to a comfortable line length by default. Turn this on to let it fill the whole pane. Tables, code and images always use the available width. This applies to this browser only."
      >
        <input
          id="full-width-reading"
          type="checkbox"
          checked={fullWidthReading}
          onchange={toggleFullWidth}
          data-testid="full-width-reading"
        />
      </SettingRow>
    </div>
  {:else if section === 'files'}
    <h1>Files &amp; links</h1>
    <h2>Notes</h2>
    <div class="group" data-testid="settings-links">
      <SettingRow title="Trash" description="Restore deleted notes, or delete them for good.">
        <a
          class="action"
          href="/trash"
          onclick={(event) => interceptClick(event, '/trash')}
          data-testid="settings-trash"
        >
          Open trash
        </a>
      </SettingRow>
    </div>
  {:else if section === 'hotkeys'}
    <h1>Hotkeys</h1>
    <h2>Shortcuts</h2>
    <p class="note">These are fixed: kaya does not rebind keys yet.</p>
    <div class="group" data-testid="hotkeys">
      {#each HOTKEYS as hotkey (hotkey.action)}
        <SettingRow title={hotkey.action} description={hotkey.where}>
          <span class="keys">
            {#each hotkey.keys as key (key)}<kbd>{key}</kbd>{/each}
          </span>
        </SettingRow>
      {/each}
    </div>
  {:else}
    <h1>About</h1>
    <h2>kaya</h2>
    <div class="group">
      <SettingRow
        title="Kaya"
        description="Markdown notes for people and agents. The CLI and the hosted MCP endpoint read and write the same notes as this app."
      />
      {#if pandanHref}
        <SettingRow title="pandan" description="Open the pandan board in a new tab.">
          <a
            class="action"
            href={pandanHref}
            target="_blank"
            rel="noopener noreferrer"
            data-testid="pandan-link"
          >
            pandan board
          </a>
        </SettingRow>
      {/if}
    </div>
  {/if}

  {#if problem}
    <p class="refused" role="alert" data-testid="problem">{problem}</p>
  {/if}
</section>

<style>
  .settings {
    max-width: 40rem;
  }

  h1 {
    margin: 0 0 var(--space-4);
    font-size: var(--type-title-large-size);
  }

  h2 {
    margin: var(--space-4) 0 0;
    padding-bottom: var(--space-2);
    border-bottom: 1px solid var(--outline-variant);
    font-size: var(--type-title-small-size);
    color: var(--on-surface-variant);
  }

  .group > :global(.row:first-child) {
    border-top: 0;
  }

  .loading,
  .note {
    margin: var(--space-3) 0 0;
    color: var(--on-surface-variant);
  }

  input[type='checkbox'] {
    width: 1.25rem;
    height: 1.25rem;
  }

  .action {
    display: inline-flex;
    align-items: center;
    min-height: 2.75rem;
    padding: 0 var(--space-3);
    border: 1px solid var(--outline);
    border-radius: var(--shape-sm);
    color: inherit;
    text-decoration: none;
  }

  .action:hover {
    background: var(--layer-hover);
  }

  .keys {
    display: inline-flex;
    gap: var(--space-1);
  }

  kbd {
    padding: 1px var(--space-2);
    border: 1px solid var(--outline-variant);
    border-radius: var(--shape-xs);
    background: var(--surface-container-low);
    font: inherit;
    font-size: var(--type-body-small-size);
  }

  .refused {
    margin-top: var(--space-4);
  }
</style>
