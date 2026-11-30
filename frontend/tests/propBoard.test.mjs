import assert from 'node:assert/strict'
import test from 'node:test'
import { boardReducer } from '../src/utils/propBoard.ts'

const now = Date.parse('2030-01-01T12:00:00Z')
function groups(line = '250.5', kickoff = now + 60000) {
  return [{ date: '01/01/2030', games: [{
    id: '10', matchup: 'BUF @ KC', kickoff: new Date(kickoff).toISOString(),
    props: [{ id: '20', player: 'Test QB', category: 'Passing Yards', line, matchup: 'BUF @ KC', time: '7:01 AM' }],
  }] }]
}
function selected() {
  return { groups: groups(), picks: { '20': 'over' }, now, loading: false, error: null, notice: null }
}

test('an empty successful refresh clears the board and explains removed selections', () => {
  const state = boardReducer(selected(), { type: 'loaded', groups: [], now })
  assert.deepEqual(state.groups, [])
  assert.deepEqual(state.picks, {})
  assert.match(state.notice, /1 pick was removed/)
})
test('a changed line requires choosing again instead of silently accepting new terms', () => {
  const state = boardReducer(selected(), { type: 'loaded', groups: groups('260.5'), now })
  assert.deepEqual(state.picks, {})
  assert.equal(state.groups[0].games[0].props[0].line, '260.5')
})
test('unchanged refresh preserves the selection', () => {
  const state = boardReducer(selected(), { type: 'loaded', groups: groups(), now })
  assert.deepEqual(state.picks, { '20': 'over' })
  assert.equal(state.notice, null)
})
test('kickoff clears selections at the exact boundary and blocks a late click', () => {
  const state = boardReducer(selected(), { type: 'tick', now: now + 60000 })
  assert.deepEqual(state.picks, {})
  assert.deepEqual(boardReducer(state, { type: 'pick', id: '20', choice: 'under', now: now + 60000 }).picks, {})
})
test('failed refresh preserves last data but blocks picks until recovery', () => {
  const state = boardReducer(selected(), { type: 'failed', message: 'Offline' })
  assert.deepEqual(state.picks, { '20': 'over' })
  assert.equal(boardReducer(state, { type: 'pick', id: '20', choice: 'under', now }), state)
  const recovered = boardReducer(state, { type: 'loaded', groups: groups(), now })
  assert.equal(recovered.error, null)
  assert.deepEqual(boardReducer(recovered, { type: 'pick', id: '20', choice: 'under', now }).picks, { '20': 'under' })
})
test('unknown prop IDs cannot enter the slip', () => {
  assert.deepEqual(boardReducer(selected(), { type: 'pick', id: '999', choice: 'over', now }).picks, { '20': 'over' })
})
test('changed player identity removes an existing selection', () => {
  const changed = groups()
  changed[0].games[0].props[0].player = 'Different QB'
  assert.deepEqual(boardReducer(selected(), { type: 'loaded', groups: changed, now }).picks, {})
})
