<!--
  KAY-209: the foot of the phone's left drawer (NOTE-62, "Phone": a panel switcher pill and a
  settings gear under the explorer). Files and Search switch the panel in place; Graph is a route,
  so it navigates (the drawer closes on any link). Replaces the bottom navigation bar, so every
  destination it carried is here: Notes (Files), Search, Graph, Settings; New note is the explorer
  toolbar's first button.

  Presentation only: the destinations are `lib/drawer.ts`'s and `lib/shell.ts`'s. The test ids are
  the ones the desktop sidebar's switcher uses (`nav-item-*`), so one spec reaches either.
-->
<script lang="ts">
  import { DRAWER_SWITCH, type DrawerPanel } from '../lib/drawer'
  import { interceptClick, type Route } from '../lib/router'
  import { NAV_DESTINATIONS, navActive } from '../lib/shell'
  import Logo from './Logo.svelte'
  import NavIcon from './NavIcon.svelte'

  const {
    route,
    panel,
    onpanel,
  }: { route: Route; panel: DrawerPanel; onpanel: (next: DrawerPanel) => void } = $props()

  const settings = NAV_DESTINATIONS.find((d) => d.label === 'Settings')
  const graph = NAV_DESTINATIONS.find((d) => d.label === 'Graph')
</script>

<nav class="foot" aria-label="Sections" data-testid="nav-column">
  <span class="brand"><Logo size={20} /><span>kaya</span></span>
  <div class="switch" role="group" aria-label="Sidebar panel">
    {#each DRAWER_SWITCH as option (option.id)}
      {#if option.id === 'graph' && graph}
        <a
          class="seg"
          href={graph.href}
          aria-current={navActive(graph, route) ? 'page' : undefined}
          aria-label={option.label}
          onclick={(event) => interceptClick(event, graph.href)}
          data-testid="nav-item-graph"
        >
          <NavIcon name={option.icon} size={20} />
          <span>{option.label}</span>
        </a>
      {:else if option.id !== 'graph'}
        <button
          type="button"
          class="seg"
          class:on={panel === option.id}
          aria-pressed={panel === option.id}
          aria-label={option.label}
          onclick={() => onpanel(option.id as DrawerPanel)}
          data-testid={option.id === 'files' ? 'nav-item-notes' : 'nav-item-search'}
        >
          <NavIcon name={option.icon} size={20} />
          <span>{option.label}</span>
        </button>
      {/if}
    {/each}
  </div>
  {#if settings}
    <a
      class="gear"
      class:on={navActive(settings, route)}
      href={settings.href}
      aria-current={navActive(settings, route) ? 'page' : undefined}
      aria-label="Settings"
      onclick={(event) => interceptClick(event, settings.href)}
      data-testid="nav-item-settings"
    >
      <NavIcon name="settings" size={22} />
    </a>
  {/if}
</nav>

<style>
  .foot {
    display: flex;
    flex: none;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-2) var(--space-3) var(--space-3);
  }

  /* The reference's vault name above the pill: here the app's mark and name. */
  .brand {
    display: inline-flex;
    flex-basis: 100%;
    align-items: center;
    gap: var(--space-2);
    padding-left: var(--space-2);
    color: var(--on-surface);
    font-size: var(--ui-size-small);
    font-weight: 600;
  }

  .switch {
    display: flex;
    flex: 1;
    min-width: 0;
    padding: var(--space-1);
    border-radius: var(--shape-full);
    background: var(--surface-container-high);
  }

  .seg,
  .gear {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 2.75rem;
    border: 0;
    border-radius: var(--shape-full);
    background: transparent;
    color: var(--on-surface-variant);
    cursor: pointer;
    font: inherit;
    font-size: var(--type-label-large-size);
    font-weight: var(--type-label-large-weight);
    text-decoration: none;
  }

  .seg {
    flex: 1;
    gap: var(--space-1);
    min-width: 0;
    padding: 0 var(--space-2);
  }

  /* Like the reference's pill, only the shown panel names itself; the others are icons. */
  .seg:not(.on) span {
    display: none;
  }

  .seg.on {
    flex: 2.2;
    background: var(--surface-container-lowest);
    box-shadow: var(--elevation-float);
    color: var(--on-surface);
  }

  .gear {
    flex: none;
    width: 3.25rem;
    height: 3.25rem;
    background: var(--surface-container-high);
    color: var(--on-surface);
  }

  .gear.on {
    background: var(--secondary-container);
    color: var(--on-secondary-container);
  }

  .seg:focus-visible,
  .gear:focus-visible {
    outline: var(--focus-ring);
    outline-offset: -2px;
  }
</style>
