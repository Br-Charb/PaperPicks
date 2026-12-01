import { useEffect, useState } from 'react'
import {
  banPlayer,
  deleteAdminProp,
  getAdminPlayers,
  getAdminProps,
  restoreAdminProp,
  unbanPlayer,
} from '../api/admin'
import Navbar from '../components/Navbar'
import { PropRecord, User } from '../types'
import './AdminPage.css'

interface AdminPageProps {
  onNavigate?: (path: string) => void
}

function AdminPage({ onNavigate }: AdminPageProps) {
  const [props, setProps] = useState<PropRecord[]>([])
  const [players, setPlayers] = useState<User[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [pendingAction, setPendingAction] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    Promise.all([getAdminProps(), getAdminPlayers()])
      .then(([adminProps, adminPlayers]) => {
        if (active) {
          setProps(adminProps)
          setPlayers(adminPlayers)
        }
      })
      .catch((cause: unknown) => {
        if (active) {
          setError(cause instanceof Error ? cause.message : 'Could not load admin data.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  async function handlePropAction(prop: PropRecord) {
    const action = prop.is_deleted ? 'restore' : 'delete'
    if (action === 'delete' && !window.confirm(`Delete ${prop.player_name}'s ${prop.stat_category} prop?`)) {
      return
    }

    const actionKey = `prop-${prop.id}`
    setPendingAction(actionKey)
    setError(null)
    try {
      if (action === 'restore') {
        const restored = await restoreAdminProp(prop.id)
        setProps((current) => current.map((item) => item.id === prop.id ? restored : item))
      } else {
        await deleteAdminProp(prop.id)
        setProps((current) => current.map((item) => item.id === prop.id ? { ...item, is_deleted: true } : item))
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update the prop.')
    } finally {
      setPendingAction(null)
    }
  }

  async function handlePlayerAction(player: User) {
    const action = player.account_status === 'suspended' ? 'unban' : 'ban'
    if (action === 'ban' && !window.confirm(`Ban ${player.username}? They will lose access immediately.`)) {
      return
    }

    setPendingAction(`player-${player.id}`)
    setError(null)
    try {
      const updated = action === 'ban' ? await banPlayer(player.id) : await unbanPlayer(player.id)
      setPlayers((current) => current.map((item) => item.id === player.id ? updated : item))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update the player.')
    } finally {
      setPendingAction(null)
    }
  }

  return (
    <div className="admin-page">
      <Navbar onNavigate={onNavigate} />
      <main className="admin-content">
        <header className="admin-heading">
          <p>Administration</p>
          <h1>Manage props and players</h1>
          <span>Deleted props can be restored. Banned players cannot sign in or use the app.</span>
        </header>

        {error && <p className="admin-error" role="alert">{error}</p>}
        {loading ? (
          <p className="admin-message" role="status">Loading admin data…</p>
        ) : (
          <>
            <section className="admin-section" aria-labelledby="admin-props-heading">
              <h2 id="admin-props-heading">Props</h2>
              {props.length === 0 ? (
                <p className="admin-message">No props found.</p>
              ) : (
                <div className="admin-table-wrap">
                  <table className="admin-table">
                    <thead>
                      <tr><th>Player / Team</th><th>Game</th><th>Market</th><th>Line</th><th>Status</th><th>Action</th></tr>
                    </thead>
                    <tbody>
                      {props.map((prop) => (
                        <tr key={prop.id} className={prop.is_deleted ? 'admin-row--inactive' : undefined}>
                          <td>{prop.player_name}</td>
                          <td>#{prop.game_id}</td>
                          <td>{prop.stat_category}</td>
                          <td>{prop.line}</td>
                          <td>{prop.is_deleted ? 'Deleted' : prop.status}</td>
                          <td>
                            <button
                              className={prop.is_deleted ? 'admin-action' : 'admin-action admin-action--danger'}
                              type="button"
                              disabled={pendingAction !== null}
                              onClick={() => void handlePropAction(prop)}
                            >
                              {pendingAction === `prop-${prop.id}` ? 'Saving…' : prop.is_deleted ? 'Restore' : 'Delete'}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <section className="admin-section" aria-labelledby="admin-players-heading">
              <h2 id="admin-players-heading">Players</h2>
              {players.length === 0 ? (
                <p className="admin-message">No player accounts found.</p>
              ) : (
                <div className="admin-table-wrap">
                  <table className="admin-table">
                    <thead>
                      <tr><th>Username</th><th>Email</th><th>Account status</th><th>Action</th></tr>
                    </thead>
                    <tbody>
                      {players.map((player) => (
                        <tr key={player.id} className={player.account_status === 'suspended' ? 'admin-row--inactive' : undefined}>
                          <td>{player.username}</td>
                          <td>{player.email}</td>
                          <td>{player.account_status === 'suspended' ? 'Banned' : 'Active'}</td>
                          <td>
                            <button
                              className={player.account_status === 'suspended' ? 'admin-action' : 'admin-action admin-action--danger'}
                              type="button"
                              disabled={pendingAction !== null}
                              onClick={() => void handlePlayerAction(player)}
                            >
                              {pendingAction === `player-${player.id}` ? 'Saving…' : player.account_status === 'suspended' ? 'Unban' : 'Ban'}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  )
}

export default AdminPage
