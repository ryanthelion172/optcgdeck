import { useState } from 'react'
import type { Card, Deck } from '../types'
import { deckSize, DECK_SIZE, type CardLookup } from '../lib/deck'
import { CardImage } from './CardImage'
import { Modal } from './ui'

function Title() {
  return (
    <h1 className="text-2xl font-bold tracking-tight">
      <span className="text-red-500">OPTCG</span> Decks
    </h1>
  )
}

const bigButton =
  'flex h-24 w-56 items-center justify-center rounded-2xl border-2 border-slate-600 bg-slate-800 text-lg font-semibold hover:border-slate-400 hover:bg-slate-700'

/** The first screen: edit a saved deck, or make a new one. */
export function HomeScreen({
  onEditDecks,
  onNewByHand,
  onNewFromPhoto,
}: {
  onEditDecks: () => void
  onNewByHand: () => void
  onNewFromPhoto: () => void
}) {
  const [choosing, setChoosing] = useState(false)
  return (
    <div className="flex h-full flex-col items-center justify-center gap-10 p-6">
      <Title />
      <div className="flex flex-col gap-6 sm:flex-row sm:gap-16">
        <button className={bigButton} onClick={onEditDecks}>
          Edit decks
        </button>
        <button className={bigButton} onClick={() => setChoosing(true)}>
          New deck
        </button>
      </div>
      {choosing && (
        <Modal title="New deck" onClose={() => setChoosing(false)}>
          <div className="flex flex-col gap-3">
            <button className="rounded-xl bg-slate-800 p-4 text-left hover:bg-slate-700" onClick={onNewByHand}>
              <span className="block font-semibold">Build by hand</span>
              <span className="text-sm text-slate-400">Start with an empty deck and add cards from the card list.</span>
            </button>
            <button className="rounded-xl bg-slate-800 p-4 text-left hover:bg-slate-700" onClick={onNewFromPhoto}>
              <span className="block font-semibold">From a photo</span>
              <span className="text-sm text-slate-400">Lay out your deck, take a photo, and the app finds the cards.</span>
            </button>
          </div>
        </Modal>
      )}
    </div>
  )
}

/** Every saved deck, to pick one to edit. */
export function DeckList({
  decks,
  lookup,
  onOpen,
  onBack,
  onNew,
}: {
  decks: Deck[]
  lookup: CardLookup
  onOpen: (id: string) => void
  onBack: () => void
  onNew: () => void
}) {
  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-3 border-b border-slate-800 px-3 py-2 pt-[max(0.5rem,env(safe-area-inset-top))]">
        <button onClick={onBack} className="rounded-lg px-3 py-2 text-sm hover:bg-slate-800" aria-label="Back to start">
          ← Back
        </button>
        <h1 className="text-base font-semibold">Your decks</h1>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        {decks.length === 0 ? (
          <div className="flex flex-col items-center gap-4 p-10 text-slate-400">
            You don't have any decks yet.
            <button onClick={onNew} className="rounded-lg bg-red-600 px-4 py-2 font-medium text-white hover:bg-red-500">
              New deck
            </button>
          </div>
        ) : (
          <ul className="mx-auto grid max-w-4xl gap-3 sm:grid-cols-2">
            {decks.map((d) => {
              const leader: Card | undefined = d.leaderId ? lookup(d.leaderId) : undefined
              return (
                <li key={d.id}>
                  <button
                    onClick={() => onOpen(d.id)}
                    className="flex w-full items-center gap-3 rounded-xl bg-slate-800 p-2 text-left hover:bg-slate-700"
                  >
                    {leader ? (
                      <CardImage card={leader} showText={false} className="!w-14 shrink-0" />
                    ) : (
                      <div className="flex aspect-[63/88] w-14 shrink-0 items-center justify-center rounded border border-dashed border-slate-600 text-center text-[10px] text-slate-500">
                        No Leader
                      </div>
                    )}
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-semibold">{d.name}</span>
                      <span className="block truncate text-sm text-slate-400">{leader?.name ?? 'No Leader yet'}</span>
                      <span className="text-xs text-slate-500">
                        {deckSize(d)}/{DECK_SIZE} cards
                      </span>
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </div>
  )
}
