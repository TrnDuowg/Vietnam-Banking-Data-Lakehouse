import { create } from 'zustand'
import { OPS_TOKEN_STORAGE_KEY } from '../api/client'
import { opsApi } from '../api/opsApi'
import type { UserInfo, UserRole } from '../api/types'

interface AuthState {
  token: string | null
  user: UserInfo | null
  isAuthenticated: boolean
  isLoading: boolean
  login: (token: string, user: UserInfo) => void
  logout: () => void
  setUser: (user: UserInfo) => void
  fetchUserProfile: () => Promise<void>
  hasRole: (role: UserRole) => boolean
  hasAnyRole: (roles: UserRole[]) => boolean
  isAdmin: () => boolean
}

export const useAuthStore = create<AuthState>((set, get) => {
  const initialToken = localStorage.getItem(OPS_TOKEN_STORAGE_KEY)

  // Listen for 401 token expiry events emitted by axios interceptor
  if (typeof window !== 'undefined') {
    window.addEventListener('lakehouse_ops_auth_expired', () => {
      set({ token: null, user: null, isAuthenticated: false })
    })
  }

  return {
    token: initialToken,
    user: null,
    isAuthenticated: Boolean(initialToken),
    isLoading: Boolean(initialToken),

    login: (token: string, user: UserInfo) => {
      localStorage.setItem(OPS_TOKEN_STORAGE_KEY, token)
      set({
        token,
        user,
        isAuthenticated: true,
        isLoading: false,
      })
    },

    logout: () => {
      localStorage.removeItem(OPS_TOKEN_STORAGE_KEY)
      set({
        token: null,
        user: null,
        isAuthenticated: false,
        isLoading: false,
      })
    },

    setUser: (user: UserInfo) => {
      set({ user })
    },

    fetchUserProfile: async () => {
      const { token } = get()
      if (!token) {
        set({ isLoading: false, isAuthenticated: false, user: null })
        return
      }

      try {
        set({ isLoading: true })
        const profile = await opsApi.getMe()
        set({
          user: profile,
          isAuthenticated: true,
          isLoading: false,
        })
      } catch (err) {
        localStorage.removeItem(OPS_TOKEN_STORAGE_KEY)
        set({
          token: null,
          user: null,
          isAuthenticated: false,
          isLoading: false,
        })
      }
    },

    hasRole: (role: UserRole) => {
      const { user } = get()
      if (!user || !user.roles) return false
      return user.roles.includes(role)
    },

    hasAnyRole: (roles: UserRole[]) => {
      const { user } = get()
      if (!user || !user.roles) return false
      return roles.some((r) => user.roles.includes(r))
    },

    isAdmin: () => {
      const { user } = get()
      if (!user || !user.roles) return false
      return user.roles.includes('ROLE_ADMIN')
    },
  }
})
