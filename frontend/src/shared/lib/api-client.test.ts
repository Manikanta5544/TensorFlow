import type { AxiosAdapter, InternalAxiosRequestConfig } from 'axios'
import { AxiosError } from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiClient, AUTH_EXPIRED_EVENT, TOKEN_KEY } from '@/shared/lib/api-client'

function failWith(status: number): AxiosAdapter {
  return (config: InternalAxiosRequestConfig) =>
    Promise.reject(
      new AxiosError('failed', String(status), config, null, {
        status,
        statusText: '',
        headers: {},
        config,
        data: {},
      }),
    )
}

describe('apiClient auth handling', () => {
  const original = apiClient.defaults.adapter

  beforeEach(() => localStorage.clear())
  afterEach(() => {
    apiClient.defaults.adapter = original
    vi.restoreAllMocks()
  })

  it('attaches the stored token as a bearer header', async () => {
    localStorage.setItem(TOKEN_KEY, 'abc')
    let seen: unknown
    apiClient.defaults.adapter = (config) => {
      seen = config.headers.Authorization
      return Promise.resolve({ data: {}, status: 200, statusText: 'OK', headers: {}, config })
    }
    await apiClient.get('/jobs')
    expect(seen).toBe('Bearer abc')
  })

  it('drops the token and signals expiry on a 401 for an authenticated request', async () => {
    localStorage.setItem(TOKEN_KEY, 'stale')
    const listener = vi.fn()
    window.addEventListener(AUTH_EXPIRED_EVENT, listener)
    apiClient.defaults.adapter = failWith(401)
    await expect(apiClient.get('/auth/me')).rejects.toBeTruthy()
    window.removeEventListener(AUTH_EXPIRED_EVENT, listener)
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull()
    expect(listener).toHaveBeenCalledTimes(1)
  })

  it('does not treat a failed login (401 without a token) as an expired session', async () => {
    const listener = vi.fn()
    window.addEventListener(AUTH_EXPIRED_EVENT, listener)
    apiClient.defaults.adapter = failWith(401)
    await expect(apiClient.post('/auth/login', {})).rejects.toBeTruthy()
    window.removeEventListener(AUTH_EXPIRED_EVENT, listener)
    expect(listener).not.toHaveBeenCalled()
  })

  it('leaves the token alone on other errors', async () => {
    localStorage.setItem(TOKEN_KEY, 'keep')
    apiClient.defaults.adapter = failWith(500)
    await expect(apiClient.get('/jobs')).rejects.toBeTruthy()
    expect(localStorage.getItem(TOKEN_KEY)).toBe('keep')
  })
})
