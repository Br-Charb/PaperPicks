import { useCallback, useEffect, useReducer, useState } from 'react'
import { getAvailableProps } from '../api/props'
import CategoryFilters from '../components/CategoryFilters'
import DateSeparator from '../components/DateSeparator'
import GameSection from '../components/GameSection'
import Navbar from '../components/Navbar'
import PredictionSlip from '../components/PredictionSlip'
import ToastBanner from '../components/ToastBanner'
import { useAuth } from '../context/useAuth'
import { Category, PickChoice, ToastMessage } from '../types'
import { hasKickedOff } from '../utils/kickoff'
import { boardReducer } from '../utils/propBoard'
import './PropsDashboard.css'

const MAX_PICKS = 6

interface PropsDashboardProps {
  onNavigate?: (path: string) => void
}

function PropsDashboard({ onNavigate }: PropsDashboardProps) {
  const { user } = useAuth()
  if (!user) {
    return (
      <div className="dashboard-page">
        <Navbar onNavigate={onNavigate} />
        <main className="board-state">
          <h1>Sign in to view NFL props</h1>
          <a
            href="/"
            onClick={(event) => {
              if (onNavigate) {
                event.preventDefault()
                onNavigate('/')
              }
            }}
          >
            Sign in
          </a>
        </main>
      </div>
    )
  }
  return <AuthenticatedBoard key={user.id} onNavigate={onNavigate} />
}

function AuthenticatedBoard({ onNavigate }: PropsDashboardProps) {
  const [selectedCategory, setSelectedCategory] = useState<Category>('All')
  const [refreshVersion, setRefreshVersion] = useState(0)
  const [toast, setToast] = useState<ToastMessage | null>(null)
  const [state, dispatch] = useReducer(boardReducer, undefined, () => ({
    groups: [],
    picks: {},
    now: Date.now(),
    loading: true,
    error: null,
    notice: null,
  }))
  const { groups: propGroups, picks: selectedPicks, now: currentTime } = state

  useEffect(() => {
    let disposed = false
    let inFlight = false
    let controller: AbortController | undefined
    async function refresh() {
      if (inFlight || disposed) return
      inFlight = true
      controller = new AbortController()
      // A hung request must eventually release the retry button.
      const timeout = window.setTimeout(() => controller?.abort(), 15000)
      dispatch({ type: 'loading' })
      try {
        const groups = await getAvailableProps(controller.signal)
        if (!disposed) dispatch({ type: 'loaded', groups, now: Date.now() })
      } catch (error) {
        if (!disposed) {
          dispatch({
            type: 'failed',
            message: controller.signal.aborted
              ? 'Loading props timed out. Please try again.'
              : error instanceof Error
                ? error.message
                : 'Could not load props. Please try again.',
          })
        }
      } finally {
        window.clearTimeout(timeout)
        inFlight = false
      }
    }
    function refreshWhenVisible() {
      if (document.visibilityState === 'visible') void refresh()
    }
    void refresh()
    const interval = window.setInterval(refreshWhenVisible, 60000)
    window.addEventListener('focus', refreshWhenVisible)
    document.addEventListener('visibilitychange', refreshWhenVisible)
    return () => {
      disposed = true
      controller?.abort()
      window.clearInterval(interval)
      window.removeEventListener('focus', refreshWhenVisible)
      document.removeEventListener('visibilitychange', refreshWhenVisible)
    }
  }, [refreshVersion])

  useEffect(() => {
    const timer = window.setInterval(() => dispatch({ type: 'tick', now: Date.now() }), 1000)
    return () => window.clearInterval(timer)
  }, [])

  const showToast = useCallback((nextToast: Omit<ToastMessage, 'id'>) => {
    setToast({ ...nextToast, id: Date.now() })
  }, [])

  const dismissToast = useCallback(() => {
    setToast(null)
  }, [])

  function handlePick(propId: string, choice: PickChoice) {
    if (!selectedPicks[propId] && Object.keys(selectedPicks).length >= MAX_PICKS) {
      showToast({
        type: 'warning',
        title: 'Maximum Picks Reached',
        message: `You can select up to ${MAX_PICKS} picks per prediction slip.`,
      })
      return
    }
    dispatch({ type: 'pick', id: propId, choice, now: Date.now() })
  }

  function removePick(propId: string) {
    dispatch({ type: 'remove', id: propId })
  }

  const clearPicks = useCallback(() => {
    dispatch({ type: 'clear' })
  }, [])

  const allProps = propGroups.flatMap((group) => group.games.flatMap((game) => game.props))
  const selectedProps = allProps.filter((prop) => selectedPicks[prop.id])
  const hasVisibleProps = allProps.some(
    (prop) => selectedCategory === 'All' || prop.category === selectedCategory,
  )

  return (
    <div className="dashboard-page">
      <Navbar onNavigate={onNavigate} />
      <ToastBanner toast={toast} onDismiss={dismissToast} />
      <main className="dashboard-layout">
        <section className="props-browser" aria-labelledby="props-title">
          <header className="page-heading">
            <p>NFL</p>
            <h1 id="props-title">NFL Props</h1>
            <span>Browse upcoming NFL games and player props. Make your predictions with virtual currency.</span>
          </header>

          <CategoryFilters
            showLegacyTDs={allProps.some((prop) => prop.category === 'TDs')}
            selected={selectedCategory}
            onChange={setSelectedCategory}
          />

          {state.notice && <p className="board-state" role="status">{state.notice}</p>}
          {state.error && (
            <div className="board-state board-error" role="alert">
              <p>{state.error}</p>
              {allProps.length > 0 && <p>Showing the last loaded props. Picking is paused until a refresh succeeds.</p>}
              <button type="button" disabled={state.loading} onClick={() => setRefreshVersion((version) => version + 1)}>
                Try again
              </button>
            </div>
          )}
          {state.loading && allProps.length === 0 && (
            <p className="board-state" role="status">Loading available props…</p>
          )}
          {!state.loading && !state.error && !hasVisibleProps && (
            <p className="board-state" role="status">
              {allProps.length === 0
                ? 'No open props in the next seven days. Check back soon.'
                : 'No props in this category. Try another category.'}
            </p>
          )}
          <div className="prop-sections" aria-busy={state.loading}>
            {propGroups.map((dateGroup) => {
              const visibleGames = dateGroup.games
                .map((game) => ({
                  ...game,
                  props: game.props.filter((prop) => selectedCategory === 'All' || prop.category === selectedCategory),
                }))
                .filter((game) => game.props.length > 0)

              if (visibleGames.length === 0) {
                return null
              }

              return (
                <section className="date-group" key={dateGroup.date}>
                  <DateSeparator date={dateGroup.date} />
                  {visibleGames.map((game) => (
                    <GameSection
                      game={game}
                      locked={!!state.error || hasKickedOff(game.kickoff, currentTime)}
                      selectedPicks={selectedPicks}
                      onPick={handlePick}
                      key={game.id}
                    />
                  ))}
                </section>
              )
            })}
          </div>
        </section>

        <PredictionSlip
          disabled={!!state.error}
          props={selectedProps}
          selectedPicks={selectedPicks}
          onPick={handlePick}
          onRemove={removePick}
          onClear={clearPicks}
          onNotify={showToast}
        />
      </main>
    </div>
  )
}

export default PropsDashboard
