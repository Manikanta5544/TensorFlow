import axios from 'axios'

// Tolerate a trailing slash (or stray whitespace) in VITE_API_URL: `https://x.app/` + `/api/v1` would otherwise
// produce `//api/v1` and 404.
const apiOrigin = (import.meta.env.VITE_API_URL ?? '').trim().replace(/\/+$/, '')
const baseURL = apiOrigin ? `${apiOrigin}/api/v1` : '/api/v1'

export const TOKEN_KEY = 'tensorflow_token'
export const AUTH_EXPIRED_EVENT = 'tensorflow:auth-expired'

export const apiClient = axios.create({ baseURL })

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY)
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// A 401 on any request that carried a token means the session is gone (expired, or revoked
// by "sign out everywhere"). Drop the token and tell the auth provider, instead of letting
// every page show its own confusing error. Login failures are 401 too but carry no token.
apiClient.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    if (
      axios.isAxiosError(error) &&
      error.response?.status === 401 &&
      error.config?.headers?.Authorization
    ) {
      localStorage.removeItem(TOKEN_KEY)
      window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT))
    }
    return Promise.reject(error)
  },
)

export interface ApiErrorBody {
  success: false
  error: {
    code: string
    message: string
    details?: unknown
  }
}

export function getApiErrorMessage(error: unknown, fallback = 'Something went wrong.'): string {
  if (axios.isAxiosError<ApiErrorBody>(error) && error.response?.data?.error?.message) {
    return error.response.data.error.message
  }
  return fallback
}
