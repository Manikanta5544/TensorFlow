import axios from 'axios'

// Tolerate a trailing slash (or stray whitespace) in VITE_API_URL: `https://x.app/` + `/api/v1` would otherwise
// produce `//api/v1` and 404.
const apiOrigin = (import.meta.env.VITE_API_URL ?? '').trim().replace(/\/+$/, '')
const baseURL = apiOrigin ? `${apiOrigin}/api/v1` : '/api/v1'

export const apiClient = axios.create({ baseURL })

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('tensorflow_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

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
