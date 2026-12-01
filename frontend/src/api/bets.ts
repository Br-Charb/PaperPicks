import { getAuthHeaders, parseErrorDetail } from './auth'
import { BetCreatePayload, BetPlacementResult, BetRecord } from '../types'

export async function placeBet(payload: BetCreatePayload): Promise<BetPlacementResult> {
  const response = await fetch('/api/bets', {
    method: 'POST',
    headers: getAuthHeaders(),
    credentials: 'include',
    body: JSON.stringify(payload),
  })

  const resJson = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(parseErrorDetail(resJson))
  }

  return resJson as BetPlacementResult
}

export async function getMyBets(options: {
  status?: 'pending' | 'completed'
  limit?: number
  offset?: number
  signal?: AbortSignal
} = {}): Promise<BetRecord[]> {
  const params = new URLSearchParams()
  if (options.status) params.set('status', options.status)
  if (options.limit !== undefined) params.set('limit', String(options.limit))
  if (options.offset !== undefined) params.set('offset', String(options.offset))
  const response = await fetch(`/api/bets?${params}`, {
    method: 'GET',
    headers: getAuthHeaders(),
    credentials: 'include',
    signal: options.signal,
  })

  const resJson = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(parseErrorDetail(resJson))
  }

  return resJson as BetRecord[]
}
