<!--
  KAY-197: the floating bottom-right status bar (NOTE-62): plain text segments, not a full-width
  bar. Backlink count, then words and characters of the live document, then the mode. What it says
  is `lib/desktopChrome.ts`'s `statusSegments`.
-->
<script lang="ts">
  import { statusSegments } from '../lib/desktopChrome'
  import type { NoteMode } from '../lib/noteMode'

  const {
    backlinks,
    text,
    mode,
  }: { backlinks: number | null; text: string; mode: NoteMode } = $props()

  const segments = $derived(statusSegments(backlinks, text))
</script>

<div class="status-bar" role="status" aria-label="Note status" data-testid="status-bar">
  {#each segments as segment (segment)}
    <span>{segment}</span>
  {/each}
  <span class="mode">{mode}</span>
</div>

<style>
  .status-bar {
    position: fixed;
    z-index: 10;
    right: 0;
    bottom: 0;
    display: flex;
    align-items: center;
    gap: var(--space-3);
    height: var(--status-bar-height);
    padding: 0 var(--space-3);
    border-top: 1px solid var(--outline-variant);
    border-left: 1px solid var(--outline-variant);
    border-top-left-radius: var(--shape-sm);
    background: var(--surface-container);
    color: var(--on-surface-variant);
    font-size: var(--ui-size-smaller);
    white-space: nowrap;
  }

  .mode {
    text-transform: capitalize;
  }
</style>
