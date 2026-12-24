import { useState } from 'react'
import { FiChevronLeft, FiChevronRight, FiEdit, FiGrid, FiList, FiPlus, FiShare } from 'react-icons/fi'
import type { Card, Deck } from '../types'
import { costCurve, countByCategory, DECK_SIZE, deckSize, maxCopies, type CardLookup, type Problem } from '../lib/deck'
import { CardImage } from './CardImage'
import { ColorDots } from './ui'

interface Props {
  deck: Deck
  lookup: CardLookup
  problems: Problem[]
  onChange: (card: Card, delta: number) => void
  onOpen: (card: Card) => void
  onPickLeader: () => void
  /** Open the card search to add cards. */
  onAddCard: () => void
  onRename: (name: string) => void
  /** Show the decklist to copy and share. */
  onExport: () => void
}

/** The deck's name, with a button to edit it in place. */
function DeckName({ name, onRename, small = false }: { name: string; onRename: (name: string) => void; small?: boolean }) {
  const text = small ? 'text-base' : 'text-xl'
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(name)
  const save = () => {
    const next = draft.trim().slice(0, 100)
    if (next && next !== name) onRename(next)
    setEditing(false)
  }
  if (editing) {
    return (
      <form
        onSubmit={(e) => {
          e.preventDefault()
          save()
        }}
      >
        <input
          autoFocus
          aria-label="Deck name"
          value={draft}
          maxLength={100}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={save}
          onKeyDown={(e) => e.key === 'Escape' && setEditing(false)}
          className={`w-full rounded-lg bg-slate-800 px-2 py-1 ${text} font-bold focus:outline-none focus:ring-2 focus:ring-red-500`}
        />
      </form>
    )
  }
  return (
    <div className="flex items-center gap-2">
      <h2 className={`min-w-0 truncate ${text} font-bold`} title={name}>
        {name}
      </h2>
      <button
        onClick={() => {
          setDraft(name)
          setEditing(true)
        }}
        aria-label="Rename deck"
        title="Rename deck"
        className="shrink-0 rounded-md p-1.5 text-lg text-slate-400 hover:bg-slate-800 hover:text-slate-200"
      >
        <FiEdit aria-hidden />
      </button>
    </div>
  )
}

const ORDER = ['Character', 'Event', 'Stage']

type View = 'images' | 'list'
const VIEW_KEY = 'deckView'
const COLLAPSED_KEY = 'deckInfoCollapsed'

/** Settings remembered on the device. Storage can be blocked (private mode); then they just aren't kept. */
function load(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}
function store(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
    // Not remembered.
  }
}

export function DeckPanel({ deck, lookup, problems, onChange, onOpen, onPickLeader, onAddCard, onRename, onExport }: Props) {
  const leader = deck.leaderId ? lookup(deck.leaderId) : undefined
  const size = deckSize(deck)
  const curve = costCurve(deck, lookup)
  const peak = Math.max(1, ...curve)
  const byCat = countByCategory(deck, lookup)
  // The card view: images unless the user last picked the list.
  const [view, setViewState] = useState<View>(() => (load(VIEW_KEY) === 'list' ? 'list' : 'images'))
  const setView = (v: View) => {
    setViewState(v)
    store(VIEW_KEY, v)
  }
  // Hide the deck info so the cards fill the page.
  const [collapsed, setCollapsedState] = useState(() => load(COLLAPSED_KEY) === '1')
  const setCollapsed = (c: boolean) => {
    setCollapsedState(c)
    store(COLLAPSED_KEY, c ? '1' : '0')
  }

  const entries = Object.entries(deck.cards)
    .map(([id, count]) => ({ card: lookup(id), id, count }))
    .sort((a, b) => {
      const ca = ORDER.indexOf(a.card?.category ?? '')
      const cb = ORDER.indexOf(b.card?.category ?? '')
      if (ca !== cb) return ca - cb
      return (a.card?.cost ?? 0) - (b.card?.cost ?? 0) || a.id.localeCompare(b.id)
    })

  return (
    <section className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
      <div hidden={collapsed} className="shrink-0 space-y-3 border-b border-slate-800 p-3 lg:w-80 lg:overflow-y-auto lg:border-b-0 lg:border-r">
        <DeckName key={deck.id} name={deck.name} onRename={onRename} />
        {leader ? (
          <div className="flex items-center gap-2 rounded-xl bg-slate-900 p-2">
            <button onClick={() => onOpen(leader)} className="flex min-w-0 flex-1 items-center gap-3 text-left">
              <CardImage card={leader} className="!w-14 shrink-0" showText={false} />
              <div className="min-w-0">
                <p className="text-xs uppercase tracking-wide text-slate-400">Leader</p>
                <p className="truncate font-semibold">{leader.name}</p>
                <p className="flex items-center gap-2 text-xs text-slate-400">
                  <ColorDots colors={leader.colors} /> {leader.id} · Life {leader.life} · {leader.power}
                </p>
              </div>
            </button>
            <button onClick={onPickLeader} className="shrink-0 rounded-lg px-2 py-1 text-sm text-slate-300 hover:bg-slate-800">
              Change
            </button>
          </div>
        ) : (
          <button
            onClick={onPickLeader}
            className="w-full rounded-xl border border-dashed border-slate-600 p-4 text-sm text-slate-300 hover:bg-slate-900"
          >
            Pick a Leader to start
          </button>
        )}

        <div className="flex items-baseline justify-between">
          <p className={`text-2xl font-bold ${size === DECK_SIZE ? 'text-green-400' : ''}`}>
            {size}
            <span className="text-base font-normal text-slate-400">/{DECK_SIZE}</span>
          </p>
          <p className="flex-1 pl-2 text-right text-xs text-slate-400">
            {ORDER.filter((c) => byCat[c]).map((c) => `${byCat[c]} ${c}${byCat[c] === 1 ? '' : 's'}`).join(' · ')}
          </p>
        </div>

        <div aria-label="Cost curve" className="flex h-16 items-end gap-1">
          {curve.map((n, cost) => (
            <div key={cost} className="flex flex-1 flex-col items-center gap-0.5">
              <span className="text-[10px] text-slate-400">{n || ''}</span>
              <div className="w-full rounded-t bg-red-500/80" style={{ height: `${(n / peak) * 36}px` }} />
              <span className="text-[10px] text-slate-500">{cost === 10 ? '10+' : cost}</span>
            </div>
          ))}
        </div>

        <button
          onClick={onExport}
          className="flex w-full items-center justify-center gap-2 rounded-lg bg-slate-800 py-2 text-sm font-medium hover:bg-slate-700"
        >
          <FiShare aria-hidden /> Export decklist
        </button>

        {problems.length > 0 ? (
          <ul className="space-y-1 text-xs text-amber-300">
            {problems.slice(0, 5).map((p) => (
              <li key={p.message}>• {p.message}</li>
            ))}
            {problems.length > 5 && <li>• and {problems.length - 5} more</li>}
          </ul>
        ) : (
          <p className="text-xs text-green-400">✓ Deck is legal</p>
        )}
      </div>

      <div className="flex min-h-0 flex-1 flex-col lg:overflow-y-auto">
      <div className="flex items-center gap-2 px-3 pt-3">
        <button
          onClick={() => setCollapsed(!collapsed)}
          aria-label={collapsed ? 'Show deck info' : 'Hide deck info'}
          aria-expanded={!collapsed}
          title={collapsed ? 'Show deck info' : 'Hide deck info'}
          className="rounded-lg bg-slate-800 p-2 text-xl text-slate-300 hover:bg-slate-700"
        >
          {collapsed ? <FiChevronRight aria-hidden /> : <FiChevronLeft aria-hidden />}
        </button>
        {collapsed && (
          <div className="flex min-w-0 items-center gap-2">
            <div className="min-w-0">
              <DeckName key={deck.id} name={deck.name} onRename={onRename} small />
            </div>
            <span className="shrink-0 text-slate-400">
              {size}/{DECK_SIZE}
            </span>
          </div>
        )}
        <div className="flex-1" />
        <div role="radiogroup" aria-label="Card view" className="flex shrink-0 gap-0.5 self-center rounded-lg bg-slate-800 p-0.5">
          {([
            ['images', 'Image view', <FiGrid key="g" />],
            ['list', 'List view', <FiList key="l" />],
          ] as const).map(([v, label, icon]) => (
            <button
              key={v}
              role="radio"
              aria-checked={view === v}
              aria-label={label}
              title={label}
              onClick={() => setView(v)}
              className={`rounded-md p-1.5 ${view === v ? 'bg-slate-600 text-white' : 'text-slate-400 hover:text-slate-200'}`}
            >
              {icon}
            </button>
          ))}
        </div>
        <button
          onClick={onAddCard}
          className="flex items-center gap-1.5 rounded-lg bg-red-600 px-3 py-2 text-sm font-medium text-white hover:bg-red-500"
        >
          <FiPlus aria-hidden /> Add card
        </button>
      </div>
      {view === 'images' ? (
        <div className="p-3">
          {entries.length === 0 && <p className="text-sm text-slate-400">No cards yet. Use Add card to find some.</p>}
          <ul className="grid grid-cols-3 gap-3 sm:grid-cols-4 md:grid-cols-5 xl:grid-cols-6 2xl:grid-cols-8">
            {entries.map(({ card, id, count }) => (
              <li key={id} className="flex flex-col gap-1">
                {card ? (
                  <>
                    <button onClick={() => onOpen(card)} className="relative" title={`${card.name} (${id})`}>
                      <CardImage card={card} />
                      <span className="absolute right-1 top-1 flex h-9 w-9 items-center justify-center rounded-full bg-gray-700/70 text-xl font-bold text-white backdrop-blur-sm">
                        {count}
                      </span>
                    </button>
                    <div className="flex items-center justify-between">
                      <button
                        aria-label={`Remove one ${card.name}`}
                        onClick={() => onChange(card, -1)}
                        className="h-7 w-7 rounded-full bg-slate-800 hover:bg-slate-700"
                      >
                        −
                      </button>
                      <button
                        aria-label={`Add one ${card.name}`}
                        onClick={() => onChange(card, 1)}
                        disabled={count >= maxCopies(id)}
                        className="h-7 w-7 rounded-full bg-slate-800 hover:bg-slate-700 disabled:opacity-40"
                      >
                        +
                      </button>
                    </div>
                  </>
                ) : (
                  <span className="text-xs text-red-300">Unknown card {id}</span>
                )}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <ul className="divide-y divide-slate-800">
          {entries.length === 0 && <li className="p-4 text-sm text-slate-400">No cards yet. Use Add card to find some.</li>}
          {entries.map(({ card, id, count }) => (
            <li key={id} className="flex items-center gap-2 px-3 py-1.5">
              {card ? (
                <button onClick={() => onOpen(card)} className="flex min-w-0 flex-1 items-center gap-2 text-left">
                  <span className="w-6 shrink-0 rounded bg-slate-800 text-center text-sm font-semibold">{card.cost ?? '-'}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm">{card.name}</span>
                    <span className="flex items-center gap-1.5 text-xs text-slate-500">
                      <ColorDots colors={card.colors} /> {id}
                    </span>
                  </span>
                </button>
              ) : (
                <span className="flex-1 text-sm text-red-300">Unknown card {id}</span>
              )}
              {card && (
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    aria-label={`Remove one ${card.name}`}
                    onClick={() => onChange(card, -1)}
                    className="h-8 w-8 rounded-full bg-slate-800 text-lg hover:bg-slate-700"
                  >
                    −
                  </button>
                  <span className="w-5 text-center font-semibold">{count}</span>
                  <button
                    aria-label={`Add one ${card.name}`}
                    onClick={() => onChange(card, 1)}
                    disabled={count >= maxCopies(id)}
                    className="h-8 w-8 rounded-full bg-slate-800 text-lg hover:bg-slate-700 disabled:opacity-40"
                  >
                    +
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      </div>
    </section>
  )
}
