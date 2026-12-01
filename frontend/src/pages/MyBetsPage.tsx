import { useEffect, useState } from 'react'
import { getMyBets } from '../api/bets'
import Navbar from '../components/Navbar'
import { BetRecord } from '../types'
import './PropsDashboard.css'
import './MyBetsPage.css'

type HistoryView = 'pending' | 'completed'
const PAGE_SIZE = 20
const statusLabels: Record<string, string> = {
  pending: 'Pending', won: 'Won', lost: 'Lost', cancelled: 'Cancelled', push: 'Push',
}

function formatDate(value: string): string {
  // SQLite may return UTC timestamps without the timezone suffix.
  const utc = /(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : `${value}Z`
  return new Date(utc).toLocaleString()
}

function BetCard({ bet }: { bet: BetRecord }) {
  return (
    <article className="bet-card" aria-labelledby={`bet-${bet.id}`}>
      <header className="bet-card-heading">
        <div>
          <h2 id={`bet-${bet.id}`}>Prediction #{bet.id}</h2>
          <p>Placed {formatDate(bet.created_at)}</p>
        </div>
        <span className={`bet-status bet-status--${bet.status}`}>{statusLabels[bet.status] ?? bet.status}</span>
      </header>
      <dl className="bet-summary">
        <div><dt>Wager</dt><dd>{bet.wager.toLocaleString()} points</dd></div>
        <div><dt>{bet.legs.some(leg => leg.status === 'push' || leg.status === 'cancelled') ? 'Original multiplier' : 'Multiplier'}</dt><dd>{bet.multiplier}×</dd></div>
        <div>
          <dt>{bet.status === 'pending' ? 'Potential payout' : bet.status === 'cancelled' ? 'Refund' : 'Actual payout'}</dt>
          <dd>{(bet.status === 'pending' ? bet.potential_payout : bet.actual_payout).toLocaleString()} points</dd>
        </div>
      </dl>
      <ul className="bet-legs">
        {bet.legs.map(leg => (
          <li key={leg.id}>
            <div>
              <strong>{leg.player_name}</strong>
              <p>{leg.stat_category === 'Game Outcome' ? 'Winning margin' : leg.stat_category}
                {' · '}{leg.pick === 'over' ? 'Over' : 'Under'} {leg.line_snapshot}</p>
              <p className="bet-matchup">{leg.matchup}</p>
              {leg.actual_value != null && <p>Result: {leg.actual_value}</p>}

            </div>
            {leg.status !== 'push' && (
              <span className={`bet-status bet-status--${leg.status}`}>{statusLabels[leg.status] ?? leg.status}</span>
            )}
          </li>
        ))}
      </ul>
    </article>
  )
}

function BetHistory({ view }: { view: HistoryView }) {
  const [page, setPage] = useState(0)
  const [bets, setBets] = useState<BetRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    getMyBets({ status: view, limit: PAGE_SIZE + 1, offset: page * PAGE_SIZE, signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setBets(result) })
      .catch(err => {
        if (!controller.signal.aborted) setError(err instanceof Error ? err.message : 'Could not load your bets.')
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [view, page, retry])

  function changePage(next: number) {
    setLoading(true)
    setError(null)
    setPage(next)
  }

  return (
    <section aria-label={`${view === 'pending' ? 'Pending' : 'Completed'} bets`} aria-busy={loading}>
      {loading ? <p className="board-state" role="status">Loading your bets...</p> : error ? (
        <div className="board-state board-error" role="alert">
          <p>{error}</p>
          <button type="button" onClick={() => {
            setLoading(true)
            setError(null)
            setRetry(value => value + 1)
          }}>Try again</button>
        </div>
      ) : bets.length === 0 ? (
        <div className="board-state">
          <p>{page > 0 ? 'No more bets on this page.' : view === 'pending' ? 'No pending bets. Your submitted predictions will appear here.' : 'No completed bets yet. Settled predictions will appear here.'}</p>
        </div>
      ) : (
        <div className="bet-list">{bets.slice(0, PAGE_SIZE).map(bet => <BetCard key={bet.id} bet={bet} />)}</div>
      )}
      <div className="bet-pagination" aria-label="Bet history pages">
        <button type="button" disabled={loading || page === 0} onClick={() => changePage(page - 1)}>Previous</button>
        <span>Page {page + 1}</span>
        <button type="button" disabled={loading || !!error || bets.length <= PAGE_SIZE} onClick={() => changePage(page + 1)}>Next</button>
      </div>
    </section>
  )
}

export default function MyBetsPage({ onNavigate }: { onNavigate: (path: string) => void }) {
  const [view, setView] = useState<HistoryView>('pending')
  return (
    <div className="dashboard-page">
      <Navbar onNavigate={onNavigate} />
      <main className="my-bets-page">
        <header className="page-heading"><p>Prediction history</p><h1>My Bets</h1></header>
        <div className="bet-tabs" role="group" aria-label="Filter bet history">
          <button type="button" aria-pressed={view === 'pending'} onClick={() => setView('pending')}>Pending</button>
          <button type="button" aria-pressed={view === 'completed'} onClick={() => setView('completed')}>Completed</button>
        </div>
        <BetHistory key={view} view={view} />
      </main>
    </div>
  )
}
