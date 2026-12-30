<!--
  KAY-197: the desktop shell's per-pane chrome (NOTE-62). A 40px tab bar holding the pane's one tab
  (the open note, or the section's name), then a 40px view header with the breadcrumb of the note's
  path, the Read | Edit | Split switch and a `...` menu. The sidebar toggles live here when their
  sidebar is collapsed or closed, which is where the reference puts them.

  Kaya has one document per pane, so the tablist has one tab. It still speaks the ARIA tabs pattern
  and reuses `lib/tabs.ts`, so a second tab later is a data change. Presentation only: what the tab
  says, the crumbs and the mode rules are `lib/desktopChrome.ts`, `lib/noteMode.ts`.
-->
<script lang="ts">
  import { breadcrumb, tabLabel, visibleCrumbs } from '../lib/desktopChrome'
  import type { NoteMode } from '../lib/noteMode'
  import { interceptClick, type Route } from '../lib/router'
  import { nextTabIndex } from '../lib/tabs'
  import type { Note } from '../lib/types'
  import type { WindowClass } from '../lib/windowClass'
  import ModeSwitch from './ModeSwitch.svelte'
  import NavIcon from './NavIcon.svelte'

  const {
    route,
    note,
    windowClass,
    noteWidth,
    mode,
    leftOpen,
    paneOpen,
    backlinkCount,
    canCreate,
    onmovetoworkspace,
    onmode,
    ontoggleleft,
    ontogglepane,
    oncreate,
  }: {
    route: Route
    note: Note | null
    windowClass: WindowClass
    noteWidth: number
    mode: NoteMode
    leftOpen: boolean
    paneOpen: boolean
    backlinkCount: number | null
    canCreate: boolean
    /** KAY-175: present only when this note can be moved to another container. */
    onmovetoworkspace?: () => void
    onmode: (next: NoteMode) => void
    ontoggleleft: () => void
    ontogglepane: () => void
    oncreate: () => void
  } = $props()

  const isNote = $derived(route.name === 'note')
  const label = $derived(tabLabel(route, note?.title ?? null))
  const crumbs = $derived(note === null ? [] : breadcrumb(note.path, note.title))
  const shownCrumbs = $derived(visibleCrumbs(crumbs))

  let menuOpen = $state(false)

  function onTabKey(event: KeyboardEvent): void {
    // One tab, so every navigation key lands on it; kept so a second tab needs no new handler.
    if (nextTabIndex(event.key, 0, 1) !== null) {
      event.preventDefault()
    }
  }

  function closeMenu(event: Event): void {
    if (menuOpen && !(event.target as Element | null)?.closest?.('.more')) {
      menuOpen = false
    }
  }

  function menuKey(event: KeyboardEvent): void {
    if (event.key === 'Escape') {
      menuOpen = false
    }
  }
</script>

<svelte:window onclick={closeMenu} onkeydown={menuKey} />

<div class="tabbar" data-testid="tab-bar">
  {#if !leftOpen}
    <button
      type="button"
      class="icon"
      onclick={ontoggleleft}
      aria-label="Show note list"
      title="Show note list (Ctrl+B)"
      data-testid="expand-list"
    >
      <NavIcon name="left-open" size={20} />
    </button>
  {/if}
  <div class="tablist" role="tablist" aria-label="Open note">
    <button
      type="button"
      role="tab"
      class="tab"
      aria-selected="true"
      onkeydown={onTabKey}
      data-testid="pane-tab"
    >
      <span class="tab-label">{label}</span>
    </button>
  </div>
  {#if canCreate}
    <button type="button" class="icon" onclick={oncreate} aria-label="New note" title="New note" data-testid="tab-new">
      <NavIcon name="add" size={20} />
    </button>
  {/if}
  {#if isNote}
    <!-- KAN-1827's one button for the supporting surface; at expanded it shows and hides the right sidebar. -->
    <button
      type="button"
      class="icon end"
      class:on={paneOpen}
      aria-expanded={paneOpen}
      aria-controls="supporting-pane"
      onclick={ontogglepane}
      aria-label="Links and history"
      title="Links and history"
      data-testid="toggle-details"
    >
      <NavIcon name={paneOpen ? 'panel-open' : 'panel'} size={20} />
      {#if backlinkCount !== null && backlinkCount > 0}
        <span class="badge" data-testid="toggle-details-count">{backlinkCount > 99 ? '99+' : backlinkCount}</span>
      {/if}
    </button>
  {/if}
</div>

{#if isNote}
  <div class="viewbar" data-testid="view-header">
    <nav class="crumbs" aria-label="Note path" title={crumbs.join(' / ')}>
      {#each shownCrumbs as crumb, index (index)}
        {#if index > 0}<span class="sep" aria-hidden="true">/</span>{/if}
        <span class="crumb" class:last={index === shownCrumbs.length - 1}>{crumb}</span>
      {/each}
    </nav>
    <ModeSwitch {mode} {windowClass} {noteWidth} onchange={onmode} />
    <div class="more">
      <button
        type="button"
        class="icon"
        aria-haspopup="menu"
        aria-expanded={menuOpen}
        onclick={() => (menuOpen = !menuOpen)}
        aria-label="More options"
        title="More options"
        data-testid="more-menu"
      >
        <NavIcon name="more" size={20} />
      </button>
      {#if menuOpen}
        <div class="menu" role="menu" data-testid="more-menu-list">
          <button type="button" role="menuitem" onclick={() => { menuOpen = false; ontogglepane() }}>
            {paneOpen ? 'Hide' : 'Show'} links and history
          </button>
          {#if onmovetoworkspace !== undefined}
            <button type="button" role="menuitem" onclick={() => { menuOpen = false; onmovetoworkspace() }} data-testid="move-to-workspace">
              Move to workspace…
            </button>
          {/if}
          <a role="menuitem" href="/graph" onclick={(event) => { menuOpen = false; interceptClick(event, '/graph') }}>Graph view</a>
          <a role="menuitem" href="/trash" onclick={(event) => { menuOpen = false; interceptClick(event, '/trash') }}>Trash</a>
        </div>
      {/if}
    </div>
  </div>
{/if}

<style>
  .tabbar,
  .viewbar {
    display: flex;
    align-items: center;
    gap: var(--space-1);
    flex: none;
    height: var(--header-height);
    padding: 0 var(--space-2);
    min-width: 0;
  }

  .tabbar {
    align-items: flex-end;
    padding-top: var(--space-1);
    background: var(--surface-container);
    border-bottom: 1px solid var(--outline-variant);
  }

  .tabbar > .icon {
    align-self: center;
  }

  .tablist {
    display: flex;
    min-width: 0;
    height: 100%;
    align-items: flex-end;
  }

  /* The active tab: a rounded top on the page background, flush with the bottom border so it reads
     as part of the page below it. 25px of content (`--tab-height`) with 4px above and below. */
  .tab {
    display: inline-flex;
    align-items: center;
    height: calc(var(--tab-height) + var(--space-2));
    max-width: 14rem;
    margin-bottom: -1px;
    padding: 0 var(--space-4);
    border: 1px solid var(--outline-variant);
    border-bottom: 1px solid var(--surface);
    border-radius: var(--shape-sm) var(--shape-sm) 0 0;
    background: var(--surface);
    color: var(--on-surface);
    cursor: default;
    font: inherit;
    font-size: var(--ui-size-small);
  }

  .tab:focus-visible {
    outline: var(--focus-ring);
    outline-offset: -2px;
  }

  .tab-label {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .end {
    margin-left: auto;
  }

  .viewbar {
    gap: var(--space-3);
    background: var(--surface);
  }

  .crumbs {
    display: flex;
    flex: 1;
    align-items: center;
    gap: var(--space-1);
    min-width: 0;
    overflow: hidden;
    color: var(--on-surface-variant);
    font-size: var(--ui-size-small);
    white-space: nowrap;
  }

  .crumb:not(.last) {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .crumb.last {
    color: var(--on-surface);
  }

  /* The segmented control is 36px by default; in the 40px header it is a 26px pill. */
  .viewbar :global(.mode-switch button) {
    min-height: 1.625rem;
    padding: 0 var(--space-3);
    font-size: var(--ui-size-small);
  }

  .icon {
    position: relative;
    display: inline-flex;
    flex: none;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    padding: 0;
    border: 0;
    border-radius: var(--shape-xs);
    background: transparent;
    color: var(--on-surface-variant);
    cursor: pointer;
  }

  .icon:hover {
    background: var(--layer-hover);
    color: var(--on-surface);
  }

  .icon.on {
    color: var(--on-surface);
  }

  .icon:focus-visible {
    outline: var(--focus-ring);
  }

  .badge {
    position: absolute;
    top: 0;
    right: 0;
    min-width: 1rem;
    padding: 0 0.2rem;
    border-radius: var(--shape-full);
    background: var(--primary);
    color: var(--on-primary);
    font-size: var(--type-label-small-size);
    line-height: 1rem;
    text-align: center;
  }

  .more {
    position: relative;
    flex: none;
  }

  .menu {
    position: absolute;
    z-index: 20;
    top: calc(100% + var(--space-1));
    right: 0;
    display: flex;
    flex-direction: column;
    min-width: 12rem;
    padding: var(--space-1);
    border: 1px solid var(--outline-variant);
    border-radius: var(--shape-sm);
    background: var(--surface-container-high);
    box-shadow: var(--elevation-float);
  }

  .menu > * {
    padding: var(--space-2) var(--space-3);
    border: 0;
    border-radius: var(--shape-xs);
    background: transparent;
    color: var(--on-surface);
    cursor: pointer;
    font: inherit;
    font-size: var(--ui-size-small);
    text-align: left;
    text-decoration: none;
  }

  .menu > *:hover,
  .menu > *:focus-visible {
    background: var(--layer-hover);
  }
</style>
