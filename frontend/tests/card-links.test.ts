// @vitest-environment jsdom
/**
 * KAY-217 (ADR 0021): a resolved card chip links out to Pandan, and a note lists the other notes
 * that cite the cards it cites. Both halves are pure and run here without a component.
 */

import { describe, expect, it } from 'vitest'

import { renderMarkdown } from '../src/lib/markdown'
import { cardHref, cardMentionRows, citedCards } from '../src/lib/wikilinks'
import type { Link, Note } from '../src/lib/types'

const card = (ref: string): Link => ({
  target_kind: 'KAN',
  target_ref: ref,
  resolved_ref: ref,
  title: 'A card',
  column: 'todo',
})

function render(source: string, links: Link[], pandanHref: string | null): HTMLDivElement {
  const holder = document.createElement('div')
  holder.append(renderMarkdown(source, { links, pandanHref }))
  return holder
}

describe('cardHref', () => {
  it('names the card in a query on the pandan origin', () => {
    expect(cardHref('https://pandan.example/', 'KAN-12')).toBe('https://pandan.example/?card=KAN-12')
  })

  it('is null without a usable origin or for a non-card ref', () => {
    expect(cardHref(null, 'KAN-12')).toBeNull()
    expect(cardHref('https://pandan.example/', 'NOTE-1')).toBeNull()
    expect(cardHref('https://pandan.example/', 'KAN-1&x=y')).toBeNull()
  })
})

describe('a resolved card chip in Read mode', () => {
  it('is an external anchor when a pandan origin is known', () => {
    const anchor = render('See [[KAN-12]].', [card('KAN-12')], 'https://pandan.example/').querySelector(
      'a.wikilink.card',
    )

    expect(anchor?.getAttribute('href')).toBe('https://pandan.example/?card=KAN-12')
    expect(anchor?.getAttribute('target')).toBe('_blank')
    expect(anchor?.getAttribute('rel')).toBe('noopener noreferrer')
    expect(anchor?.textContent).toBe('KAN-12')
  })

  it('stays an inert chip with no origin, and an unresolved card never links', () => {
    const none = render('[[KAN-12]]', [card('KAN-12')], null)
    expect(none.querySelector('a')).toBeNull()
    expect(none.querySelector('span.wikilink.resolved.card')).not.toBeNull()

    const unresolved = render('[[KAN-99]]', [], 'https://pandan.example/')
    expect(unresolved.querySelector('a')).toBeNull()
    expect(unresolved.querySelector('span.wikilink.unresolved')).not.toBeNull()
  })
})

describe('citedCards', () => {
  it('lists each canonical card or epic once, in order, ignoring fenced code', () => {
    const body = 'a [[kan-012]] b [[EPIC-3]] [[KAN-12]]\n```\n[[KAN-7]]\n```\n[[A Title]]'

    expect(citedCards(body)).toEqual(['KAN-12', 'EPIC-3'])
  })
})

describe('cardMentionRows', () => {
  const note = (ref: string, title: string) => ({ ref, title }) as Note

  it('drops the open note and any card nobody else cites', () => {
    const rows = cardMentionRows(
      { 'KAN-12': [note('NOTE-1', 'Me'), note('NOTE-2', 'Plan')], 'EPIC-3': [note('NOTE-1', 'Me')] },
      'NOTE-1',
    )

    expect(rows).toEqual([{ card: 'KAN-12', notes: [note('NOTE-2', 'Plan')] }])
  })
})
