<script lang="ts">
  import { ApiError } from '../lib/api'
  import { listMentions } from '../lib/notes'
  import { interceptClick, routeHref } from '../lib/router'
  import type { Note } from '../lib/types'
  import { cardMentionRows, citedCards, type CardMentionRow } from '../lib/wikilinks'

  /**
   * KAY-217 (ADR 0021): "Also cited in". For each Pandan card or epic the open note cites, the other
   * notes that cite it. The cards are read from the note's own text and the answer comes from
   * `/mentions`, both local to kaya, so this section works with pandan down. Capped so a note full
   * of refs is not a request storm; the cap is a count of requests, not of rows.
   */
  const { note }: { note: Note | null } = $props()

  const MAX_CARDS = 8

  let rows: CardMentionRow[] = $state([])

  $effect(() => {
    const ref = note?.ref
    // A save moves `updated_at`, and the body may have gained or lost a card.
    void note?.updated_at
    const cards = note === null ? [] : citedCards(note.body).slice(0, MAX_CARDS)
    if (ref === undefined || cards.length === 0) {
      rows = []
      return
    }
    let live = true
    Promise.all(
      cards.map((card) =>
        listMentions(card).then(
          (notes) => [card, notes] as const,
          (error: unknown) => {
            if (error instanceof ApiError && error.isUnauthenticated) {
              throw error
            }
            return [card, [] as Note[]] as const
          },
        ),
      ),
    ).then(
      (answers) => {
        if (live) {
          rows = cardMentionRows(Object.fromEntries(answers), ref)
        }
      },
      () => {
        if (live) {
          rows = []
        }
      },
    )
    return () => {
      live = false
    }
  })
</script>

{#if rows.length > 0}
  <section class="cards" aria-label="Also cited in" data-testid="card-mentions">
    <h3>Also cited in</h3>
    {#each rows as row (row.card)}
      <p class="card">{row.card}</p>
      <ul>
        {#each row.notes as other (other.ref)}
          <li>
            <a
              href={routeHref({ name: 'note', ref: other.ref })}
              onclick={(event) => interceptClick(event, `/notes/${other.ref}`)}>{other.title}</a
            >
          </li>
        {/each}
      </ul>
    {/each}
  </section>
{/if}

<style>
  .cards {
    padding: 0.5rem 0.5rem 0;
  }

  h3 {
    margin: 0 0 0.25rem;
    color: var(--on-surface-variant);
    font-size: var(--type-label-medium-size);
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }

  .card {
    margin: 0.4rem 0 0;
    font-family: var(--mono);
    font-size: var(--type-label-medium-size);
  }

  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  a {
    display: block;
    overflow: hidden;
    padding: 0.2rem 0;
    color: inherit;
    font-size: var(--type-body-medium-size);
    text-decoration: none;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
</style>
