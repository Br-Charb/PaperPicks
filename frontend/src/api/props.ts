import type { DateGroup } from '../types'
import { getAuthHeaders, parseErrorDetail } from './auth'

export async function getAvailableProps(signal?: AbortSignal): Promise<DateGroup[]> {
  const response = await fetch('/api/props', {
    headers: getAuthHeaders(),
    credentials: 'include',
    cache: 'no-store',
    signal,
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(response.status === 401
      ? 'Your session has expired. Please sign in again.'
      : parseErrorDetail(data))
  }
  if (!Array.isArray(data)) {
    throw new Error('The prop board returned an invalid response. Please try again.')
  }
  return data as DateGroup[]
}
