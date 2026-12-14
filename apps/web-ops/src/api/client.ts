import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios'

export const OPS_TOKEN_STORAGE_KEY = 'lakehouse_ops_jwt_token'

export const apiClient = axios.create({
  baseURL: (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/+$/, ''),
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
})

// Attach Bearer token from localStorage to every outgoing request
apiClient.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = localStorage.getItem(OPS_TOKEN_STORAGE_KEY)
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error: AxiosError) => Promise.reject(error)
)

// Intercept 401 unauthorized responses to invalidate session cleanly
apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      const currentPath = window.location.pathname
      // Do not redirect if already on login page
      if (currentPath !== '/login') {
        localStorage.removeItem(OPS_TOKEN_STORAGE_KEY)
        window.dispatchEvent(new CustomEvent('lakehouse_ops_auth_expired'))
      }
    }
    return Promise.reject(error)
  }
)
