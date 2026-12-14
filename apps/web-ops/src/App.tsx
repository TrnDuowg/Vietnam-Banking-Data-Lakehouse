import React, { Suspense, lazy, useState, useEffect } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useAuthStore } from './stores/authStore'
import { Layout, type NavTabId } from './components/Layout'
import { ProtectedRoute } from './components/ProtectedRoute'

const LoginPage = lazy(() => import('./pages/LoginPage').then((m) => ({ default: m.LoginPage })))
const UsersPage = lazy(() => import('./pages/UsersPage').then((m) => ({ default: m.UsersPage })))
const MdmPage = lazy(() => import('./pages/MdmPage').then((m) => ({ default: m.MdmPage })))
const AuditLogsPage = lazy(() => import('./pages/AuditLogsPage').then((m) => ({ default: m.AuditLogsPage })))
const DataCatalogPage = lazy(() => import('./pages/DataCatalogPage').then((m) => ({ default: m.DataCatalogPage })))
const PipelineOpsPage = lazy(() => import('./pages/PipelineOpsPage').then((m) => ({ default: m.PipelineOpsPage })))

const PageFallback = () => (
  <div className="p-8 text-center text-xs font-mono text-[var(--text-muted)]">
    Đang nạp mô-đun vận hành...
  </div>
)

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 2, // 2 minutes
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

export function App() {
  const { isAuthenticated, isLoading, fetchUserProfile, isAdmin } = useAuthStore()
  const [activeTab, setActiveTab] = useState<NavTabId>('mdm')
  const [isLoginRoute, setIsLoginRoute] = useState<boolean>(false)

  // Initialize Auth context on mount
  useEffect(() => {
    fetchUserProfile()
  }, [fetchUserProfile])

  // Synchronize route from browser URL
  useEffect(() => {
    const syncRouteFromPath = () => {
      const path = window.location.pathname
      if (path === '/login') {
        setIsLoginRoute(true)
      } else if (path.startsWith('/users')) {
        setIsLoginRoute(false)
        setActiveTab('users')
      } else if (path.startsWith('/mdm')) {
        setIsLoginRoute(false)
        setActiveTab('mdm')
      } else if (path.startsWith('/audit')) {
        setIsLoginRoute(false)
        setActiveTab('audit')
      } else if (path.startsWith('/catalog')) {
        setIsLoginRoute(false)
        setActiveTab('catalog')
      } else if (path.startsWith('/pipeline')) {
        setIsLoginRoute(false)
        setActiveTab('pipeline')
      } else {
        setIsLoginRoute(false)
        // Default landing tab: if admin go to /users or /mdm
        setActiveTab('mdm')
      }
    }

    syncRouteFromPath()
    window.addEventListener('popstate', syncRouteFromPath)
    return () => window.removeEventListener('popstate', syncRouteFromPath)
  }, [])

  useEffect(() => {
    if (!isAuthenticated) {
      queryClient.clear()
    }
  }, [isAuthenticated])

  // Handle Tab navigation with browser history sync
  const handleTabChange = (tab: NavTabId) => {
    setActiveTab(tab)
    window.history.pushState({}, '', `/${tab}`)
  }

  // If user is not authenticated or navigated to /login, render LoginPage
  if (!isLoading && (!isAuthenticated || isLoginRoute)) {
    return (
      <QueryClientProvider client={queryClient}>
        <Suspense fallback={<PageFallback />}>
          <LoginPage
            onSuccess={() => {
              setIsLoginRoute(false)
              const nextTab: NavTabId = isAdmin() ? 'users' : 'mdm'
              setActiveTab(nextTab)
              window.history.pushState({}, '', `/${nextTab}`)
            }}
          />
        </Suspense>
      </QueryClientProvider>
    )
  }

  return (
    <QueryClientProvider client={queryClient}>
      <Layout activeTab={activeTab} onTabChange={handleTabChange}>
        <Suspense fallback={<PageFallback />}>
          {activeTab === 'users' && (
            <ProtectedRoute allowedRoles={['ROLE_ADMIN']}>
              <UsersPage />
            </ProtectedRoute>
          )}
          {activeTab === 'mdm' && (
            <ProtectedRoute allowedRoles={['ROLE_ADMIN', 'ROLE_DATA_ENGINEER', 'ROLE_AUDITOR']}>
              <MdmPage />
            </ProtectedRoute>
          )}
          {activeTab === 'audit' && (
            <ProtectedRoute allowedRoles={['ROLE_ADMIN', 'ROLE_AUDITOR']}>
              <AuditLogsPage />
            </ProtectedRoute>
          )}
          {activeTab === 'catalog' && (
            <ProtectedRoute allowedRoles={['ROLE_ADMIN', 'ROLE_DATA_ENGINEER', 'ROLE_AUDITOR', 'ROLE_VIEWER']}>
              <DataCatalogPage />
            </ProtectedRoute>
          )}
          {activeTab === 'pipeline' && (
            <ProtectedRoute allowedRoles={['ROLE_ADMIN', 'ROLE_DATA_ENGINEER', 'ROLE_AUDITOR', 'ROLE_VIEWER']}>
              <PipelineOpsPage />
            </ProtectedRoute>
          )}
        </Suspense>
      </Layout>
    </QueryClientProvider>
  )
}
