import { getAuthHeaders, parseErrorDetail } from './auth'
import { PropRecord, User } from '../types'

async function request<T>(path: string, method = 'GET'): Promise<T> {
  const response = await fetch(path, {
    method,
    headers: getAuthHeaders(),
    credentials: 'include',
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(parseErrorDetail(data))
  }
  return data as T
}

export function getAdminProps(): Promise<PropRecord[]> {
  return request('/api/admin/props')
}

export function getAdminPlayers(): Promise<User[]> {
  return request('/api/admin/users')
}

export function deleteAdminProp(propId: number): Promise<void> {
  return request(`/api/admin/props/${propId}`, 'DELETE')
}

export function restoreAdminProp(propId: number): Promise<PropRecord> {
  return request(`/api/admin/props/${propId}/restore`, 'POST')
}

export function banPlayer(userId: number): Promise<User> {
  return request(`/api/admin/users/${userId}/ban`, 'POST')
}

export function unbanPlayer(userId: number): Promise<User> {
  return request(`/api/admin/users/${userId}/unban`, 'POST')
}
