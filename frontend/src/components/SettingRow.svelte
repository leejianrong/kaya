<!--
  KAY-207: one row of a settings group, the Obsidian pattern: the name and its description on the
  left, the control on the right, a thin separator above every row but the first. The control is
  the child. `labelFor` ties the name to a form control so the whole name is a click target.
-->
<script lang="ts">
  import type { Snippet } from 'svelte'

  let {
    title,
    description,
    labelFor,
    helpId,
    children,
  }: {
    title: string
    description?: string
    labelFor?: string
    helpId?: string
    children?: Snippet
  } = $props()
</script>

<div class="row">
  <div class="text">
    {#if labelFor}
      <label class="title" for={labelFor}>{title}</label>
    {:else}
      <span class="title">{title}</span>
    {/if}
    {#if description}
      <p class="description" data-testid={helpId}>{description}</p>
    {/if}
  </div>
  {#if children}
    <div class="control">{@render children()}</div>
  {/if}
</div>

<style>
  .row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-4);
    min-height: 2.75rem;
    padding: var(--space-3) 0;
    border-top: 1px solid var(--outline-variant);
  }

  .text {
    flex: 1;
    min-width: 0;
  }

  .title {
    font-size: var(--type-body-large-size);
    font-weight: 500;
  }

  .description {
    margin: 2px 0 0;
    color: var(--on-surface-variant);
    font-size: var(--type-body-medium-size);
    line-height: 1.45;
  }

  .control {
    flex: none;
    display: flex;
    align-items: center;
    gap: var(--space-2);
  }
</style>
