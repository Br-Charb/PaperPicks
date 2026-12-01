import { useEffect, useState } from 'react'
import { getLeaderboard } from '../api/leaderboard'
import Navbar from '../components/Navbar'
import { LeaderboardData, LeaderboardEntry } from '../types'
import './PropsDashboard.css'
import './LeaderboardPage.css'

interface LeaderboardPageProps {
  onNavigate?: (path: string) => void
}

function LeaderboardRow({ entry }: { entry: LeaderboardEntry }) {
  return (
    <tr className={entry.is_current_user ? 'leaderboard-row leaderboard-row--you' : 'leaderboard-row'}>
      <td className="leaderboard-rank">#{entry.rank}</td>
      <td>
        {entry.username}
        {entry.is_current_user && <span className="leaderboard-you-badge">You</span>}
      </td>
      <td className="leaderboard-balance">{entry.balance.toLocaleString()}</td>
    </tr>
  )
}

function LeaderboardPage({ onNavigate }: LeaderboardPageProps) {
  const [data, setData] = useState<LeaderboardData | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    getLeaderboard()
      .then(result => { if (active) setData(result) })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Could not load the leaderboard.') })
    return () => { active = false }
  }, [])

  // Show your own row under the table if you're not in the top list
  const youAreListed = data?.entries.some(entry => entry.is_current_user) ?? false

  return (
    <div className="dashboard-page">
      <Navbar onNavigate={onNavigate} />
      <main className="leaderboard-page">
        <header className="page-heading">
          <p>Rankings</p>
          <h1>Leaderboard</h1>
        </header>

        {error && <div className="board-state board-error"><p>{error}</p></div>}
        {!error && !data && <div className="board-state"><p>Loading leaderboard...</p></div>}

        {data && (
          <>
            <table className="leaderboard-table">
              <thead>
                <tr>
                  <th>Rank</th>
                  <th>Player</th>
                  <th className="leaderboard-balance">Balance</th>
                </tr>
              </thead>
              <tbody>
                {data.entries.map(entry => (
                  <LeaderboardRow key={entry.username} entry={entry} />
                ))}
              </tbody>
            </table>

            {!youAreListed && (
              <table className="leaderboard-table leaderboard-table--you">
                <tbody>
                  <LeaderboardRow entry={data.current_user} />
                </tbody>
              </table>
            )}
          </>
        )}
      </main>
    </div>
  )
}

export default LeaderboardPage
