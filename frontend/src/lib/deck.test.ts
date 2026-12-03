import { describe, expect, it } from 'vitest'
import type { Card, Deck } from '../types'
import { changeCount, costCurve, defaultDeckName, exportDecklist, parseDecklist, validateDeck } from './deck'

function card(id: string, over: Partial<Card> = {}): Card {
  return {
    id,
    name: id,
    category: 'Character',
    colors: ['Red'],
    cost: 1,
    life: null,
    power: 1000,
    counter: 1000,
    attributes: [],
    types: [],
    effect: '',
    trigger: '',
    rarity: 'C',
    set: id.split('-')[0],
    pack: null,
    block: 1,
    image: '',
    ...over,
  }
}

const leader = card('OP01-001', { category: 'Leader', colors: ['Red', 'Green'], cost: null, life: 5 })
const db: Record<string, Card> = { [leader.id]: leader }
for (let i = 10; i < 30; i++) db[`OP01-0${i}`] = card(`OP01-0${i}`, { cost: i % 8 })
db['OP02-050'] = card('OP02-050', { colors: ['Blue'] })
db['OP08-072'] = card('OP08-072', { colors: ['Red'] })
const lookup = (id: string) => db[id]

function legalDeck(): Deck {
  const cards: Record<string, number> = {}
  // 12 x 4 + 1 x 2 = 50
  for (let i = 10; i < 22; i++) cards[`OP01-0${i}`] = 4
  cards['OP01-022'] = 2
  return { id: 'd', name: 'Test', leaderId: leader.id, cards }
}

describe('validateDeck', () => {
  it('accepts a legal 50-card deck', () => {
    expect(validateDeck(legalDeck(), lookup)).toEqual([])
  })

  it('requires a Leader and exactly 50 cards', () => {
    const deck = { ...legalDeck(), leaderId: null, cards: { 'OP01-010': 4 } }
    const msgs = validateDeck(deck, lookup).map((p) => p.message)
    expect(msgs).toContain('Choose a Leader.')
    expect(msgs).toContain('Deck has 4 cards; add 46 more.')
  })

  it('flags cards that do not share a color with the Leader', () => {
    const deck = legalDeck()
    deck.cards['OP01-022'] = 1
    deck.cards['OP02-050'] = 1
    expect(validateDeck(deck, lookup).map((p) => p.message)).toEqual([
      "OP02-050 (OP02-050) doesn't share a color with your Leader.",
    ])
  })
})

describe('changeCount', () => {
  it('caps copies at 4 and removes at 0', () => {
    let deck = legalDeck()
    deck = changeCount(deck, db['OP01-010'], 1)
    expect(deck.cards['OP01-010']).toBe(4)
    deck = changeCount(deck, db['OP01-010'], -4)
    expect(deck.cards['OP01-010']).toBeUndefined()
  })

  it('allows unlimited copies of OP08-072 and OP16-042', () => {
    let deck = legalDeck()
    for (let i = 0; i < 10; i++) deck = changeCount(deck, db['OP08-072'], 1)
    expect(deck.cards['OP08-072']).toBe(10)
    delete deck.cards['OP01-010']
    delete deck.cards['OP01-022']
    // 11 x 4 = 44, plus 6 Biscuit Warriors = 50
    deck.cards['OP08-072'] = 6
    expect(validateDeck(deck, lookup)).toEqual([])
  })

  it('sets the Leader instead of adding it to the deck', () => {
    const deck = changeCount({ ...legalDeck(), leaderId: null }, leader, 1)
    expect(deck.leaderId).toBe(leader.id)
  })
})

describe('decklist text', () => {
  it('round-trips through export and parse', () => {
    const deck = legalDeck()
    const parsed = parseDecklist(exportDecklist(deck), lookup)
    expect(parsed.leaderId).toBe(deck.leaderId)
    expect(parsed.cards).toEqual(deck.cards)
    expect(parsed.skipped).toEqual([])
  })

  it('adds card names after the numbers, and still round-trips', () => {
    // Names that could trip the parser: another card's number, and a trailing "x2".
    const named = (id: string) => db[id] && { ...db[id], name: id === leader.id ? 'Luffy (OP01-011)' : 'Nami x2' }
    const deck = legalDeck()
    const text = exportDecklist(deck, named)
    const first = Object.keys(deck.cards).sort()[0]
    expect(text.split('\n')[0]).toBe(`1x${deck.leaderId} Luffy (OP01-011)`)
    expect(text).toContain(`${deck.cards[first]}x${first} Nami x2`)
    const parsed = parseDecklist(text, named)
    expect(parsed.leaderId).toBe(deck.leaderId)
    expect(parsed.cards).toEqual(deck.cards)
    expect(parsed.skipped).toEqual([])
  })

  it('understands other common formats and skips junk', () => {
    const text = '4 OP01-010\nop01-011 x3\n2 Some Name (OP01-012)\nhello\n1xZZ99-999'
    const parsed = parseDecklist(text, lookup)
    expect(parsed.cards).toEqual({ 'OP01-010': 4, 'OP01-011': 3, 'OP01-012': 2 })
    expect(parsed.skipped).toEqual(['hello', '1xZZ99-999'])
  })
})

it('builds a cost curve', () => {
  const curve = costCurve(legalDeck(), lookup)
  expect(curve.reduce((a, b) => a + b, 0)).toBe(50)
})

describe('defaultDeckName', () => {
  const date = new Date(2026, 10, 1)
  it('uses the Leader name and the date', () => {
    expect(defaultDeckName({ ...leader, name: 'Zoro' }, [], date)).toBe(`Zoro ${date.toLocaleDateString()}`)
  })
  it('uses the smallest free "New deck N" when no Leader was found', () => {
    expect(defaultDeckName(undefined, [])).toBe('New deck 1')
    expect(defaultDeckName(undefined, ['New deck 1', 'New deck 3', 'Zoro'])).toBe('New deck 2')
  })
})
