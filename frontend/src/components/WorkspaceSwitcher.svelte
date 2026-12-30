<!--
  KAY-175: which container the note list shows (ADR 0017): your personal notes, or one workspace.

  A native `<select>`, on purpose: it is the one control that is already a good picker with a mouse,
  a keyboard, a screen reader and a phone, at every window class. It renders nothing until the
  person belongs to a workspace, so an account that never uses them sees the app exactly as before.
  The choice is `App.svelte`'s (it scopes the list, create and search and is remembered); this only
  asks. The link beside it is the way to the member screen under Settings.
-->
<script lang="ts">
  import { interceptClick } from '../lib/router'
  import { type Container, type Workspace, roleLabel } from '../lib/workspaces'

  const {
    workspaces,
    container,
    onswitch,
  }: {
    workspaces: Workspace[]
    container: Container
    /** `false` refuses the switch (unsaved edits kept); the select is then put back. */
    onswitch: (next: Container) => boolean
  } = $props()

  function change(event: Event): void {
    const select = event.currentTarget as HTMLSelectElement
    if (!onswitch(select.value === 'personal' ? null : Number(select.value))) {
      select.value = container === null ? 'personal' : String(container)
    }
  }
</script>

{#if workspaces.length > 0}
  <div class="switcher" data-testid="workspace-switcher">
    <label class="visually-hidden" for="workspace-select">Workspace</label>
    <select id="workspace-select" value={container === null ? 'personal' : String(container)} onchange={change}>
      <option value="personal">Personal</option>
      {#each workspaces as workspace (workspace.id)}
        <option value={String(workspace.id)}>{workspace.name} ({roleLabel(workspace.role).toLowerCase()})</option>
      {/each}
    </select>
    <a
      class="manage"
      href="/workspaces"
      onclick={(event) => interceptClick(event, '/workspaces')}
      data-testid="workspace-manage-link">Manage</a
    >
  </div>
{/if}

<style>
  .switcher {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    padding: 0.75rem 1rem 0;
    background: var(--surface-container);
    border-right: 1px solid var(--outline-variant);
  }

  select {
    flex: 1;
    min-width: 0;
    min-height: 2.5rem;
    padding: 0 0.75rem;
    border: 1px solid var(--outline);
    border-radius: var(--shape-sm);
    background: var(--surface-container-low);
    color: var(--on-surface);
    font: inherit;
    font-size: var(--type-body-medium-size);
  }

  .manage {
    flex: none;
    padding: 0.5rem 0.25rem;
    color: var(--primary);
    font-size: var(--type-label-large-size);
    font-weight: var(--type-label-large-weight);
    text-decoration: none;
  }

  .visually-hidden {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }

  @media (max-width: 599.98px) {
    .switcher {
      border-right: 0;
    }

    select {
      min-height: 2.75rem;
    }

    .manage {
      display: inline-flex;
      align-items: center;
      min-height: 2.75rem;
    }
  }
</style>
