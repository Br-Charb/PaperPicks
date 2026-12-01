import type { DateGroup, PickChoice, SelectedPicks } from '../types'

export interface BoardState {
  groups: DateGroup[]
  picks: SelectedPicks
  now: number
  loading: boolean
  error: string | null
  notice: string | null
}

export type BoardAction =
  | { type: 'loading' }
  | { type: 'loaded'; groups: DateGroup[]; now: number }
  | { type: 'failed'; message: string }
  | { type: 'tick'; now: number }
  | { type: 'pick'; id: string; choice: PickChoice; now: number }
  | { type: 'remove'; id: string }
  | { type: 'clear' }

export function indexProps(groups: DateGroup[]) {
  return new Map(groups.flatMap(group => group.games.flatMap(game =>
    game.props.map(prop => [prop.id, { prop, kickoff: Date.parse(game.kickoff), gameId: game.id }] as const),
  )))
}

export function boardReducer(state: BoardState, action: BoardAction): BoardState {
  if (action.type === 'loading') return { ...state, loading: true }
  if (action.type === 'failed') return { ...state, loading: false, error: action.message }
  if (action.type === 'remove') {
    const picks = { ...state.picks }
    delete picks[action.id]
    return { ...state, picks }
  }
  if (action.type === 'clear') {
    return { ...state, picks: {}, notice: null }
  }
  if (action.type === 'pick') {
    const entry = indexProps(state.groups).get(action.id)
    if (state.error || !entry || !(entry.kickoff > action.now)) return state
    const picks = { ...state.picks }
    if (picks[action.id] === action.choice) delete picks[action.id]
    else picks[action.id] = action.choice
    return { ...state, picks }
  }

  const groups = action.type === 'loaded' ? action.groups : state.groups
  const previous = indexProps(state.groups)
  const next = indexProps(groups)
  const picks = Object.fromEntries(Object.entries(state.picks).filter(([id]) => {
    const old = previous.get(id)
    const current = next.get(id)
    return old && current && current.kickoff > action.now
      && old.gameId === current.gameId
      && old.prop.line === current.prop.line
      && old.prop.player === current.prop.player
      && old.prop.category === current.prop.category
      && old.prop.matchup === current.prop.matchup
  }))
  const removed = Object.keys(state.picks).length - Object.keys(picks).length
  return {
    ...state, groups, picks, now: action.now,
    ...(action.type === 'loaded' ? { loading: false, error: null } : {}),
    notice: removed > 0
      ? `${removed} ${removed === 1 ? 'pick was' : 'picks were'} removed because the game started or the prop changed or became unavailable. Review the board before selecting again.`
      : state.notice,
  }
}
