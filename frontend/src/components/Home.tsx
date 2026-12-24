import { useEffect, useRef, useState, type ReactNode } from 'react'
import { FaCamera, FaMagnifyingGlass } from 'react-icons/fa6'
import { FiCopy, FiEdit, FiMoreVertical, FiPlus, FiShare, FiTrash2 } from 'react-icons/fi'
import { SlPencil } from 'react-icons/sl'
import type { Card, Deck } from '../types'
import { deckSize, DECK_SIZE, exportDecklist, type CardLookup } from '../lib/deck'
import { CardImage } from './CardImage'
import { Button, Modal } from './ui'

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
      <div className="flex gap-6 sm:gap-12 lg:gap-20">
        {choices.map((c) => (
          <button
            key={c.label}
            onClick={c.onClick}
            className="flex aspect-square w-40 flex-col items-center justify-center gap-4 rounded-3xl border-2 border-slate-600 bg-slate-800 text-lg font-semibold hover:border-slate-400 hover:bg-slate-700 sm:w-60 sm:text-xl lg:w-72 lg:text-2xl"
          >
            <span className="flex h-14 items-center text-5xl sm:h-20 sm:text-6xl lg:h-24 lg:text-7xl" aria-hidden>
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
        { label: 'New deck', icon: <FiPlus className="scale-125" />, onClick: onNewDeck },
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

/** The ⋮ button on a deck tile and its menu. */
function DeckMenu({
  name,
  onClone,
  onRename,
  onExport,
  onDelete,
}: {
  name: string
  onClone: () => void
  onRename: () => void
  onExport: () => void
  onDelete: () => void
}) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !ref.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', close)
    document.addEventListener('keydown', close)
    return () => {
      document.removeEventListener('pointerdown', close)
      document.removeEventListener('keydown', close)
    }
  }, [open])
  const item = (label: string, icon: ReactNode, action: () => void, danger = false) => (
    <button
      role="menuitem"
      onClick={() => {
        setOpen(false)
        action()
      }}
      className={`flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-slate-700 ${danger ? 'text-red-400' : ''}`}
    >
      {icon}
      {label}
    </button>
  )
  return (
    <div ref={ref} className="absolute right-1.5 top-1.5">
      <button
        onClick={() => setOpen(!open)}
        aria-label={`Options for ${name}`}
        aria-haspopup="menu"
        aria-expanded={open}
        className="flex h-8 w-8 items-center justify-center rounded-full bg-black/70 text-lg text-white hover:bg-black/90"
      >
        <FiMoreVertical aria-hidden />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-10 mt-1 w-44 overflow-hidden rounded-lg border border-slate-700 bg-slate-800 py-1 shadow-xl">
          {item('Clone', <FiCopy aria-hidden />, onClone)}
          {item('Rename', <FiEdit aria-hidden />, onRename)}
          {item('Export decklist', <FiShare aria-hidden />, onExport)}
          {/* TODO(folders): add "Move to folder" here when folders come to the app (backend: PR 17). */}
          {item('Delete', <FiTrash2 aria-hidden />, onDelete, true)}
        </div>
      )}
    </div>
  )
}

function RenameDialog({ name, onSave, onClose }: { name: string; onSave: (name: string) => void; onClose: () => void }) {
  const [draft, setDraft] = useState(name)
  const save = () => {
    const next = draft.trim().slice(0, 100)
    if (next) onSave(next)
    onClose()
  }
  return (
    <Modal title="Rename deck" onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          save()
        }}
        className="flex flex-col gap-3"
      >
        <input
          autoFocus
          aria-label="Deck name"
          value={draft}
          maxLength={100}
          onChange={(e) => setDraft(e.target.value)}
          className="rounded-lg bg-slate-800 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-red-500"
        />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit">
            Save
          </Button>
        </div>
      </form>
    </Modal>
  )
}

/** A deck's decklist, to copy and share. */
function ExportDialog({ deck, lookup, onClose }: { deck: Deck; lookup: CardLookup; onClose: () => void }) {
  const text = exportDecklist(deck, lookup)
  const [note, setNote] = useState('')
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setNote('Copied to clipboard.')
    } catch {
      setNote('Could not copy. Select the text and copy it manually.')
    }
  }
  return (
    <Modal title={`Decklist: ${deck.name}`} onClose={onClose}>
      <textarea
        readOnly
        value={text}
        rows={12}
        spellCheck={false}
        aria-label="Decklist"
        onFocus={(e) => e.target.select()}
        className="w-full rounded-lg bg-slate-800 p-2 font-mono text-sm focus:outline-none focus:ring-2 focus:ring-red-500"
      />
      {note && <p className="mt-2 text-sm text-slate-300">{note}</p>}
      <div className="mt-3 flex justify-end gap-2">
        <Button onClick={onClose}>Close</Button>
        <Button variant="primary" onClick={() => void copy()}>
          Copy decklist
        </Button>
      </div>
    </Modal>
  )
}

function DeleteDialog({ name, onDelete, onClose }: { name: string; onDelete: () => Promise<void>; onClose: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const confirm = async () => {
    setBusy(true)
    setError('')
    try {
      await onDelete()
      onClose()
    } catch (e) {
      setError(`${(e as Error).message}. The deck was not deleted.`)
      setBusy(false)
    }
  }
  return (
    <Modal title="Delete deck" onClose={onClose}>
      <p className="text-sm">
        Delete <b>{name}</b>? This can't be undone.
      </p>
      {error && <p className="mt-2 text-sm text-red-300">{error}</p>}
      <div className="mt-4 flex justify-end gap-2">
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="danger" onClick={() => void confirm()} disabled={busy}>
          {busy ? 'Deleting…' : 'Delete'}
        </Button>
      </div>
    </Modal>
  )
}

/** Every saved deck, to pick one to edit. */
export function DeckList({
  decks,
  lookup,
  onOpen,
  onBack,
  onNew,
  onClone,
  onRename,
  onDelete,
}: {
  decks: Deck[]
  lookup: CardLookup
  onOpen: (id: string) => void
  onBack: () => void
  onNew: () => void
  onClone: (deck: Deck) => void
  onRename: (id: string, name: string) => void
  /** Rejects if the deck couldn't be deleted. */
  onDelete: (id: string) => Promise<void>
}) {
  const [renaming, setRenaming] = useState<Deck | null>(null)
  const [deleting, setDeleting] = useState<Deck | null>(null)
  const [exporting, setExporting] = useState<Deck | null>(null)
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
                <li key={d.id} className="relative">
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
                  <DeckMenu
                    name={d.name}
                    onClone={() => onClone(d)}
                    onRename={() => setRenaming(d)}
                    onExport={() => setExporting(d)}
                    onDelete={() => setDeleting(d)}
                  />
                </li>
              )
            })}
          </ul>
        )}
      </div>
      {renaming && (
        <RenameDialog name={renaming.name} onSave={(name) => onRename(renaming.id, name)} onClose={() => setRenaming(null)} />
      )}
      {exporting && <ExportDialog deck={exporting} lookup={lookup} onClose={() => setExporting(null)} />}
      {deleting && <DeleteDialog name={deleting.name} onDelete={() => onDelete(deleting.id)} onClose={() => setDeleting(null)} />}
    </div>
  )
}
