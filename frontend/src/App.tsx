import { useCallback, useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from 'react'
import { Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router'
import type { Card, Deck } from './types'
import { deleteDeck as deleteDeckOnServer, fetchCards, fetchDecks, saveDeck } from './lib/api'
import { DeckSaver, type SaveStatus } from './lib/deckSaver'
import { changeCount, deckSize, matchesLeader, newDeck, nextNewDeckName, validateDeck, DECK_SIZE } from './lib/deck'
import { emptyFilters, type Filters } from './lib/search'
import { applyTheme, initialTheme, type Theme } from './lib/theme'
import { CardBrowser } from './components/CardBrowser'
import { DeckPanel } from './components/DeckPanel'
import { CardDetail } from './components/CardDetail'
import { DecklistModal } from './components/DecklistModal'
import { ScanModal } from './components/ScanModal'
import { DeckList, HomeScreen, NewDeckScreen } from './components/Home'
import { Button } from './components/ui'

function filtersFor(leader: Card | undefined): Filters {
  return { ...emptyFilters, colors: leader ? [...leader.colors] : [] }
}

const SAVE_LABELS: Record<SaveStatus, string> = { saved: 'Saved', saving: 'Saving…', error: 'Not saved' }

export default function App() {
  const [theme, setTheme] = useState<Theme>(initialTheme)
  useEffect(() => applyTheme(theme), [theme])
  const toggleTheme = () => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))

  const [cards, setCards] = useState<Card[] | null>(null)
  const [decks, setDecks] = useState<Deck[] | null>(null)
  const [error, setError] = useState('')
  const [saveStatus, setSaveStatus] = useState<SaveStatus>('saved')
  // The deck objects the server already has. Any deck in state that differs
  // from its entry here gets saved.
  const synced = useRef(new Map<string, Deck>())
  const [saver] = useState(() => new DeckSaver(saveDeck, deleteDeckOnServer, setSaveStatus))
  // Screens are routes: / (start), /new (how to start a new deck), /decks (deck list), /decks/:deckId (builder).
  const navigate = useNavigate()
  const [scanning, setScanning] = useState(false)
  const byId = useMemo(() => new Map((cards ?? []).map((c) => [c.id, c])), [cards])
  const lookup = useCallback((id: string) => byId.get(id), [byId])

  useEffect(() => {
    let cancelled = false
    Promise.all([fetchCards(), fetchDecks()]).then(
      ([loadedCards, loadedDecks]) => {
        if (cancelled) return
        synced.current = new Map(loadedDecks.map((d) => [d.id, d]))
        setDecks(loadedDecks)
        setCards(loadedCards)
      },
      (e: Error) => !cancelled && setError(e.message),
    )
    return () => {
      cancelled = true
    }
  }, [])

  // Save every deck that changed since the last render.
  useEffect(() => {
    if (!decks) return
    for (const d of decks) if (synced.current.get(d.id) !== d) saver.schedule(d)
    synced.current = new Map(decks.map((d) => [d.id, d]))
  }, [decks, saver])

  // Send unsaved changes before the page is hidden or closed (e.g. switching apps on a phone).
  useEffect(() => {
    const flush = () => {
      if (document.visibilityState === 'hidden') void saver.flush(true)
    }
    const warn = (e: BeforeUnloadEvent) => {
      if (saveStatus !== 'saved') e.preventDefault()
    }
    document.addEventListener('visibilitychange', flush)
    window.addEventListener('pagehide', flush)
    window.addEventListener('beforeunload', warn)
    return () => {
      document.removeEventListener('visibilitychange', flush)
      window.removeEventListener('pagehide', flush)
      window.removeEventListener('beforeunload', warn)
    }
  }, [saver, saveStatus])

  if (error || !cards || !decks) {
    return (
      <div className="p-6">
        <h1 className="mb-3 text-base font-bold tracking-tight">
          <span className="text-red-500">OPTCG</span> Decks
        </h1>
        {error ? (
          <p className="text-red-300">
            {error}. Is the backend running? Start it with <code>uvicorn app.main:app</code> in the backend folder.
          </p>
        ) : (
          <p className="text-slate-400">Loading cards and decks…</p>
        )}
      </div>
    )
  }
  if (cards.length === 0) {
    return (
      <p className="p-6 text-slate-300">
        The card database is empty. Run <code>python scripts/import_cards.py</code> in the backend folder, then
        restart the backend.
      </p>
    )
  }
  // `adding`: open the card search straight away (an empty deck needs a Leader and cards).
  const openNew = (d: Deck, adding = false) => {
    setDecks((all) => all && [...all, d])
    navigate(`/decks/${d.id}`, { state: { adding } })
  }
  /** A copy of a deck, placed right after it in the list, named "<name> (copy)" (or "(copy 2)" and so on). */
  const cloneDeck = (source: Deck) => {
    const names = new Set(decks.map((d) => d.name))
    let name = `${source.name} (copy)`
    for (let n = 2; names.has(name); n++) name = `${source.name} (copy ${n})`
    const copy: Deck = { ...newDeck(name.slice(0, 100)), leaderId: source.leaderId, cards: { ...source.cards } }
    setDecks((all) => {
      if (!all) return all
      const i = all.findIndex((d) => d.id === source.id)
      return [...all.slice(0, i + 1), copy, ...all.slice(i + 1)]
    })
  }
  const newByHand = () => openNew(newDeck(nextNewDeckName(decks.map((d) => d.name))), true)

  return (
    <>
      <Routes>
        <Route
          path="/"
          element={
            <HomeScreen onEditDecks={() => navigate('/decks')} onNewDeck={() => navigate('/new')} />
          }
        />
        <Route
          path="/new"
          element={
            <NewDeckScreen
              onFromPhoto={() => setScanning(true)}
              onFromScratch={newByHand}
              onBack={() => navigate('/')}
            />
          }
        />
        <Route
          path="/decks"
          element={
            <DeckList
              decks={decks}
              lookup={lookup}
              onOpen={(id) => navigate(`/decks/${id}`)}
              onBack={() => navigate('/')}
              onNew={() => navigate('/new')}
              onClone={cloneDeck}
              onRename={(id, name) => setDecks((all) => all && all.map((d) => (d.id === id ? { ...d, name } : d)))}
              onDelete={async (id) => {
                await saver.delete(id)
                setDecks((all) => all && all.filter((d) => d.id !== id))
              }}
            />
          }
        />
        <Route
          path="/decks/:deckId"
          element={
            <BuilderRoute
              cards={cards}
              decks={decks}
              setDecks={setDecks}
              saver={saver}
              saveStatus={saveStatus}
              theme={theme}
              onToggleTheme={toggleTheme}
            />
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      {scanning && (
        <ScanModal
          cards={cards}
          lookup={lookup}
          deckNames={decks.map((d) => d.name)}
          onCreate={(name, leaderId, scanned) => {
            setScanning(false)
            openNew({ ...newDeck(name), leaderId, cards: scanned })
          }}
          onClose={() => setScanning(false)}
        />
      )}
    </>
  )
}


type BuilderProps = {
  cards: Card[]
  decks: Deck[]
  setDecks: Dispatch<SetStateAction<Deck[] | null>>
  saver: DeckSaver
  saveStatus: SaveStatus
  theme: Theme
  onToggleTheme: () => void
}

/** /decks/:deckId: the builder for that deck, or back to the deck list if there's no such deck. */
function BuilderRoute(props: BuilderProps) {
  const { deckId = '' } = useParams()
  const location = useLocation()
  if (!props.decks.some((d) => d.id === deckId)) return <Navigate to="/decks" replace />
  const adding = (location.state as { adding?: boolean } | null)?.adding ?? false
  return <Builder key={deckId} deckId={deckId} startAdding={adding} {...props} />
}

function Builder({
  deckId: currentId,
  startAdding,
  cards,
  decks,
  setDecks,
  saver,
  saveStatus,
  theme,
  onToggleTheme,
}: BuilderProps & { deckId: string; startAdding: boolean }) {
  const navigate = useNavigate()
  const onHome = () => navigate('/')
  const onDeckList = () => navigate('/decks')
  const [filters, setFilters] = useState<Filters>(emptyFilters)
  const [selected, setSelected] = useState<Card | null>(null)
  const [showList, setShowList] = useState(false)
  const [showScan, setShowScan] = useState(false)
  // The card search, shown over the deck while adding cards.
  const [adding, setAdding] = useState(startAdding)
  const [deleting, setDeleting] = useState(false)

  const byId = useMemo(() => new Map(cards.map((c) => [c.id, c])), [cards])
  const lookup = useCallback((id: string) => byId.get(id), [byId])
  const sets = useMemo(() => [...new Set(cards.map((c) => c.set))].sort(), [cards])

  const deck = decks.find((d) => d.id === currentId) ?? decks[0]
  const leader = deck.leaderId ? lookup(deck.leaderId) : undefined
  const problems = useMemo(() => validateDeck(deck, lookup), [deck, lookup])

  // Every change is applied to the latest saved deck (not a copy from the last
  // render), so quick taps in a row can't overwrite each other.
  const modifyDeck = (id: string, fn: (d: Deck) => Deck) =>
    setDecks((all) => all && all.map((d) => (d.id === id ? fn(d) : d)))
  const addDeck = (d: Deck, startAdding = false) => {
    setDecks((all) => all && [...all, d])
    navigate(`/decks/${d.id}`, { state: { adding: startAdding } })
  }
  const change = (card: Card, delta: number) => modifyDeck(deck.id, (d) => changeCount(d, card, delta))

  const createDeck = () => {
    addDeck(newDeck(nextNewDeckName(decks.map((d) => d.name))), true)
  }
  const createFromScan = (name: string, leaderId: string | null, scanned: Record<string, number>) => {
    const d = {
      ...newDeck(name),
      leaderId,
      cards: scanned,
    }
    setShowScan(false)
    addDeck(d)
  }
  const deleteDeck = async () => {
    if (!confirm(`Delete "${deck.name}"?`)) return
    const id = deck.id
    setDeleting(true)
    try {
      await saver.delete(id)
    } catch (e) {
      alert(`${(e as Error).message}. The deck was not deleted.`)
      return
    } finally {
      setDeleting(false)
    }
    setDecks((all) => all && all.filter((d) => d.id !== id))
    onDeckList()
  }
  const pickLeader = () => {
    setFilters({ ...emptyFilters, leaders: true })
    setAdding(true)
  }
  const addFromBrowser = (card: Card) => {
    change(card, 1)
    // After choosing a Leader, show cards in its colors.
    if (card.category === 'Leader') setFilters(filtersFor(card))
  }

  // When the deck (or card data) changes, start from the Leader's colors.
  const leaderId = deck.leaderId
  useEffect(() => {
    setFilters(filtersFor(leaderId ? byId.get(leaderId) : undefined))
  }, [currentId, byId]) // eslint-disable-line react-hooks/exhaustive-deps

  const size = deckSize(deck)

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-center gap-2 border-b border-slate-800 px-3 py-2 pt-[max(0.5rem,env(safe-area-inset-top))]">
        <button onClick={onDeckList} className="rounded-lg px-2 py-2 text-sm hover:bg-slate-800" title="Back to your decks">
          ← Decks
        </button>
        <button onClick={onHome} className="mr-2 text-base font-bold tracking-tight" title="Back to the start screen">
          <span className="text-red-500">OPTCG</span> Decks
        </button>
        <select
          aria-label="Current deck"
          value={currentId}
          onChange={(e) => navigate(`/decks/${e.target.value}`)}
          className="min-w-0 max-w-[50vw] flex-1 rounded-lg bg-slate-800 px-2 py-2 text-sm sm:flex-none"
        >
          {decks.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
        <SaveIndicator status={saveStatus} onRetry={() => void saver.retry()} />
        <button
          onClick={onToggleTheme}
          aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          className="ml-auto flex h-9 w-9 items-center sm:order-last justify-center rounded-lg bg-slate-800 text-lg hover:bg-slate-700"
        >
          {theme === 'dark' ? '☀️' : '🌙'}
        </button>
        <div className="flex flex-wrap gap-1.5">
          <Button onClick={createDeck} title="New deck">New</Button>
          <Button onClick={() => setShowList(true)} title="Import or export a decklist">
            Decklist
          </Button>
          <Button variant="danger" onClick={() => void deleteDeck()} title="Delete deck" disabled={deleting}>
            Delete
          </Button>
          <Button variant="primary" onClick={() => setShowScan(true)}>
            Create deck from photo
          </Button>
        </div>
      </header>

      <main className="flex min-h-0 flex-1 flex-col">
        <DeckPanel
          deck={deck}
          lookup={lookup}
          problems={problems}
          onChange={change}
          onOpen={setSelected}
          onPickLeader={pickLeader}
          onAddCard={() => setAdding(true)}
          onRename={(name) => modifyDeck(deck.id, (d) => ({ ...d, name }))}
          onExport={() => setShowList(true)}
        />
      </main>

      {adding && (
        // Adding cards: the card browser over the deck, until the advanced search replaces it.
        <div className="fixed inset-0 z-40 flex flex-col bg-slate-950" role="dialog" aria-modal="true" aria-label="Add cards">
          <div className="flex items-center justify-between gap-2 border-b border-slate-800 px-3 py-2 pt-[max(0.5rem,env(safe-area-inset-top))]">
            <h2 className="font-semibold">
              Add cards to {deck.name} <span className="font-normal text-slate-400">· {size}/{DECK_SIZE}</span>
            </h2>
            <Button variant="primary" onClick={() => setAdding(false)}>
              Done
            </Button>
          </div>
          <div className="flex min-h-0 flex-1 flex-col">
            <CardBrowser
              cards={cards}
              sets={sets}
              filters={filters}
              setFilters={setFilters}
              leader={leader}
              counts={deck.cards}
              onAdd={addFromBrowser}
              onOpen={setSelected}
            />
          </div>
        </div>
      )}

      {selected && (
        <CardDetail
          card={selected}
          count={deck.cards[selected.id] ?? 0}
          isLeader={deck.leaderId === selected.id}
          fitsLeader={matchesLeader(selected, leader)}
          onChange={(delta) => change(selected, delta)}
          onClose={() => setSelected(null)}
        />
      )}
      {showScan && (
        <ScanModal cards={cards} lookup={lookup} deckNames={decks.map((d) => d.name)} onCreate={createFromScan} onClose={() => setShowScan(false)} />
      )}
      {showList && (
        <DecklistModal
          deck={deck}
          lookup={lookup}
          onImport={(leaderId, imported) =>
            modifyDeck(deck.id, (d) => ({ ...d, leaderId: leaderId ?? d.leaderId, cards: imported }))
          }
          onClose={() => setShowList(false)}
        />
      )}
    </div>
  )
}

function SaveIndicator({ status, onRetry }: { status: SaveStatus; onRetry: () => void }) {
  if (status === 'error') {
    return (
      <button onClick={onRetry} className="text-xs text-red-400 underline" title="Try saving again">
        Not saved · Retry
      </button>
    )
  }
  return (
    <span className="text-xs text-slate-500" aria-live="polite">
      {SAVE_LABELS[status]}
    </span>
  )
}
