<!--
  KAY-207: the frame around every Settings page. A category list on the left and the page on the
  right at medium and expanded; on compact the list and a category are separate screens (list, then
  detail with a back button), so the list never squeezes the page. What shows is
  `lib/settingsNav.ts`'s call, not a media query here.

  It holds no state and reads no credential: it is only links, which is why `/tokens` can sit inside
  it for a signed-in visitor while still rendering bare for one with no credential yet.

  Pages are children. The frame owns the padding and measure (`--pane-pad`, `--pane-max`), so the
  heading sits in the same place on every page (KAY-188: "header does not move between Settings and
  Tokens").
-->
<script lang="ts">
  import type { Snippet } from 'svelte'

  import {
    SETTINGS_CATEGORIES,
    activeCategory,
    settingsScreen,
  } from '../lib/settingsNav'
  import { interceptClick, type Route } from '../lib/router'
  import type { WindowClass } from '../lib/windowClass'

  let {
    route,
    windowClass,
    children,
  }: { route: Route; windowClass: WindowClass; children: Snippet } = $props()

  const screen = $derived(settingsScreen(windowClass, route))
  const active = $derived(activeCategory(route, windowClass))
  const groups = $derived(
    [...new Set(SETTINGS_CATEGORIES.map((category) => category.group))].map((name) => ({
      name,
      items: SETTINGS_CATEGORIES.filter((category) => category.group === name),
    })),
  )
</script>

<div class="frame" class:single={screen !== 'both'} data-testid="settings-frame" data-screen={screen}>
  {#if screen !== 'detail'}
    <nav class="categories" aria-label="Settings" data-testid="settings-categories">
      {#if screen === 'list'}
        <h1 class="list-title">Settings</h1>
      {/if}
      {#each groups as group (group.name)}
        <h2 class="group">{group.name}</h2>
        <ul>
          {#each group.items as category (category.id)}
            <li>
              <a
                href={category.href}
                class:active={active === category.id}
                aria-current={active === category.id ? 'page' : undefined}
                onclick={(event) => interceptClick(event, category.href)}
                data-testid="settings-category-{category.id}"
              >
                {category.label}
              </a>
            </li>
          {/each}
        </ul>
      {/each}
    </nav>
  {/if}

  {#if screen !== 'list'}
    <div class="pane" data-testid="settings-pane">
      {#if screen === 'detail'}
        <a
          class="back"
          href="/settings"
          onclick={(event) => interceptClick(event, '/settings')}
          data-testid="settings-back"
        >
          <span aria-hidden="true">‹</span>
          Settings
        </a>
      {/if}
      <div class="content">
        {@render children()}
      </div>
    </div>
  {/if}
</div>

<style>
  .frame {
    --pane-pad: 0;
    --pane-max: none;
    display: grid;
    grid-template-columns: minmax(10rem, 14rem) minmax(0, 1fr);
    min-height: 100%;
  }

  .frame.single {
    grid-template-columns: minmax(0, 1fr);
  }

  .categories {
    position: sticky;
    top: 0;
    align-self: start;
    padding: var(--space-4) var(--space-3);
    border-right: 1px solid var(--outline-variant);
    background: var(--surface-container-low);
    min-height: 100%;
  }

  .single .categories {
    border-right: 0;
    background: none;
  }

  .list-title {
    margin: 0 var(--space-2) var(--space-2);
    font-size: var(--type-title-large-size);
  }

  .group {
    margin: var(--space-4) var(--space-2) var(--space-1);
    color: var(--on-surface-variant);
    font-size: var(--type-label-medium-size);
    font-weight: 500;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }

  .group:first-of-type {
    margin-top: var(--space-2);
  }

  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .categories a {
    display: flex;
    align-items: center;
    min-height: 2rem;
    padding: 0 var(--space-3);
    border-radius: var(--shape-xs);
    color: inherit;
    font-size: var(--type-body-large-size);
    text-decoration: none;
  }

  .single .categories a {
    min-height: 2.75rem;
  }

  .categories a:hover {
    background: var(--layer-hover);
  }

  .categories a.active {
    background: var(--secondary-container);
    color: var(--on-secondary-container);
  }

  .pane {
    min-width: 0;
  }

  .content {
    max-width: 40rem;
    padding: 2rem 2rem 3rem;
    --pane-pad: 0;
    --pane-max: none;
  }

  .single .content {
    padding: var(--space-2) var(--space-4) 2rem;
  }

  .back {
    display: inline-flex;
    align-items: center;
    gap: var(--space-1);
    min-height: 2.75rem;
    margin: var(--space-1) var(--space-2) 0;
    padding: 0 var(--space-3);
    color: var(--primary);
    text-decoration: none;
  }
</style>
