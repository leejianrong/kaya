<!--
  KAY-205: the lines of a search hit that matched, with the match highlighted. Text only: a line is
  cut at its marks (`lib/search.ts`) and each piece is a text node, so a note's own markup is never
  parsed. Shared by the desktop Search panel and the compact/medium result rows.
-->
<script lang="ts">
  import { highlightSegments, type MatchLine } from '../lib/search'

  const { lines }: { lines: MatchLine[] } = $props()
</script>

{#each lines as line, index (index)}
  <span class="line" data-testid="match-line">{#each highlightSegments(line) as segment, at (at)}{#if segment.hit}<mark>{segment.text}</mark>{:else}{segment.text}{/if}{/each}</span>
{/each}

<style>
  .line {
    display: block;
    overflow: hidden;
    color: var(--on-surface-variant);
    font-size: var(--ui-size-smaller);
    line-height: 1.4;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  mark {
    border-radius: var(--shape-xs);
    background: var(--tertiary-container);
    color: var(--on-tertiary-container);
  }
</style>
