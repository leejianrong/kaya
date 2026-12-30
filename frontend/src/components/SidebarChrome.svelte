<!--
  KAY-197: the two strips that frame the left sidebar on desktop (NOTE-62): a 40px top row with the
  panel switcher (Notes, Graph) and the collapse toggle, and a footer with the app name and
  Settings. `part` picks one; `App.svelte` places them above and below the list so the sidebar is
  one full-height column. Presentation only: destinations are `lib/shell.ts`'s.
-->
<script lang="ts">
  import { interceptClick, type Route } from '../lib/router'
  import { NAV_DESTINATIONS, navActive } from '../lib/shell'
  import Logo from './Logo.svelte'
  import NavIcon from './NavIcon.svelte'

  const {
    part,
    route,
    ontoggle,
    searchOpen = false,
    onsearch,
    onleavesearch,
  }: {
    part: 'top' | 'footer'
    route: Route
    ontoggle?: () => void
    /** KAY-205: the sidebar shows the Search panel instead of the note list. */
    searchOpen?: boolean
    onsearch?: () => void
    /** Any section link returns the sidebar to its note list. */
    onleavesearch?: () => void
  } = $props()

  const switcher = NAV_DESTINATIONS.filter((d) => d.label !== 'Settings')
  const settings = NAV_DESTINATIONS.find((d) => d.label === 'Settings')
</script>

{#if part === 'top'}
  <nav class="top" aria-label="Sections" data-testid="nav-column">
    {#each switcher as destination (destination.label)}
      {@const active = navActive(destination, route) && !(searchOpen && destination.label === 'Notes')}
      <a
        class="icon"
        class:active
        href={destination.href}
        aria-current={active ? 'page' : undefined}
        aria-label={destination.label}
        title={destination.label}
        onclick={(event) => {
          onleavesearch?.()
          interceptClick(event, destination.href)
        }}
        data-testid={`nav-item-${destination.label.toLowerCase()}`}
      >
        <NavIcon name={destination.icon} size={20} />
      </a>
      {#if destination.label === 'Notes'}
        <button
          type="button"
          class="icon"
          class:active={searchOpen}
          aria-pressed={searchOpen}
          aria-keyshortcuts="Control+Shift+F Meta+Shift+F"
          aria-label="Search"
          title="Search (Ctrl+Shift+F)"
          onclick={onsearch}
          data-testid="nav-item-search"
        >
          <NavIcon name="search" size={20} />
        </button>
      {/if}
    {/each}
    <button
      type="button"
      class="icon end"
      aria-expanded="true"
      aria-controls="list-panel"
      aria-keyshortcuts="Control+B Meta+B"
      onclick={ontoggle}
      aria-label="Hide note list"
      title="Hide note list (Ctrl+B)"
      data-testid="toggle-list"
    >
      <NavIcon name="left-close" size={20} />
    </button>
  </nav>
{:else if settings}
  {@const active = navActive(settings, route)}
  <footer class="footer">
    <a class="brand" href="/" onclick={(event) => interceptClick(event, '/')}>
      <Logo size={20} />
      <span>kaya</span>
    </a>
    <a
      class="icon"
      class:active
      href={settings.href}
      aria-current={active ? 'page' : undefined}
      aria-label="Settings"
      title="Settings"
      onclick={(event) => interceptClick(event, settings.href)}
      data-testid="nav-item-settings"
    >
      <NavIcon name="settings" size={20} />
    </a>
  </footer>
{/if}

<style>
  .top,
  .footer {
    display: flex;
    flex: none;
    align-items: center;
    gap: var(--space-1);
    padding: 0 var(--space-2);
  }

  .top {
    height: var(--header-height);
    border-bottom: 1px solid var(--outline-variant);
  }

  .footer {
    justify-content: space-between;
    height: var(--header-height);
    border-top: 1px solid var(--outline-variant);
  }

  .icon {
    display: inline-flex;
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

  .icon.active {
    background: var(--secondary-container);
    color: var(--on-secondary-container);
  }

  .icon:focus-visible,
  .brand:focus-visible {
    outline: var(--focus-ring);
  }

  .end {
    margin-left: auto;
  }

  .brand {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    color: var(--on-surface);
    font-size: var(--ui-size-small);
    font-weight: 600;
    text-decoration: none;
  }
</style>
