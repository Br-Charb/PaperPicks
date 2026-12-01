import { getAuthHeaders, parseErrorDetail } from './auth'
import { LeaderboardData } from '../types'

export async function getLeaderboard(limit = 50): Promise<LeaderboardData> {
  const response = await fetch(`/api/leaderboard?limit=${limit}`, {
    method: 'GET',
    headers: getAuthHeaders(),
    credentials: 'include',
  })

  const resJson = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(parseErrorDetail(resJson))
  }

  return resJson as LeaderboardData
}
