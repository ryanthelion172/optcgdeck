import type { ReactNode } from 'react'
import { FaCamera, FaMagnifyingGlass } from 'react-icons/fa6'
import { FiPlus } from 'react-icons/fi'
import { SlPencil } from 'react-icons/sl'
import type { Card, Deck } from '../types'
import { deckSize, DECK_SIZE, type CardLookup } from '../lib/deck'
import { CardImage } from './CardImage'

type Choice = { label: string; icon: ReactNode; onClick: () => void }

/** A centered title over two big square buttons: the layout of the start and new-deck screens. */
function ChoiceScreen({ choices, onBack }: { choices: [Choice, Choice]; onBack?: () => void }) {
  return (
    <div className="relative flex h-full flex-col items-center justify-center gap-10 p-6">
      {onBack && (
        <button
          onClick={onBack}
          className="absolute left-3 top-[max(0.5rem,env(safe-area-inset-top))] rounded-lg px-3 py-2 text-sm hover:bg-slate-800"
          aria-label="Back to start"
        >
          ← Back
        </button>
      )}
      <h1 className="text-2xl font-bold tracking-tight">
        <span className="text-red-500">OPTCG</span> Decks
      </h1>
      <div className="flex gap-6 sm:gap-16">
        {choices.map((c) => (
          <button
            key={c.label}
            onClick={c.onClick}
            className="flex aspect-square w-36 flex-col items-center justify-center gap-3 rounded-2xl border-2 border-slate-600 bg-slate-800 text-lg font-semibold hover:border-slate-400 hover:bg-slate-700 sm:w-44"
          >
            <span className="flex h-12 items-center text-4xl" aria-hidden>
              {c.icon}
            </span>
            {c.label}
          </button>
        ))}
      </div>
    </div>
  )
}

/** The first screen: edit a saved deck, or make a new one. */
export function HomeScreen({ onEditDecks, onNewDeck }: { onEditDecks: () => void; onNewDeck: () => void }) {
  return (
    <ChoiceScreen
      choices={[
        { label: 'Edit deck', icon: <SlPencil />, onClick: onEditDecks },
        { label: 'New deck', icon: <FiPlus className="text-5xl" />, onClick: onNewDeck },
      ]}
    />
  )
}

/** How to start a new deck: from a photo, or from scratch. */
export function NewDeckScreen({
  onFromPhoto,
  onFromScratch,
  onBack,
}: {
  onFromPhoto: () => void
  onFromScratch: () => void
  onBack: () => void
}) {
  return (
    <ChoiceScreen
      onBack={onBack}
      choices={[
        { label: 'From a photo', icon: <FaCamera />, onClick: onFromPhoto },
        { label: 'From scratch', icon: <FaMagnifyingGlass />, onClick: onFromScratch },
      ]}
    />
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
          <ul className="mx-auto grid max-w-5xl grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
            {decks.map((d) => {
              const leader: Card | undefined = d.leaderId ? lookup(d.leaderId) : undefined
              return (
                <li key={d.id}>
                  <button
                    onClick={() => onOpen(d.id)}
                    title={`${d.name}: ${leader?.name ?? 'no Leader yet'}, ${deckSize(d)}/${DECK_SIZE} cards`}
                    className="flex w-full flex-col overflow-hidden rounded-xl border-2 border-slate-700 bg-slate-800 text-left hover:border-slate-400"
                  >
                    {leader ? (
                      <CardImage card={leader} showText={false} className="!rounded-none" />
                    ) : (
                      <div className="flex aspect-[5/7] w-full items-center justify-center text-sm text-slate-500">
                        No Leader yet
                      </div>
                    )}
                    <span className="block truncate px-2 py-2 text-center text-sm font-semibold">{d.name}</span>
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
