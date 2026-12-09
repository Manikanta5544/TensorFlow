import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense } from 'react'
import { Navigate, Route, BrowserRouter, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from '@/features/auth/auth-context'
import { JobsListPage } from '@/features/jobs/components/JobsListPage'
import { Navbar } from '@/shared/components/Navbar'
import { ProtectedRoute } from '@/shared/components/ProtectedRoute'

// Route-level code splitting: the landing route (job list) ships eagerly; forms, dashboards
// and their validation libraries load on demand, keeping the first paint small.
const named = <T extends string>(load: () => Promise<Record<T, React.ComponentType>>, key: T) =>
  lazy(() => load().then((m) => ({ default: m[key] })))
const LoginPage = named(() => import('@/features/auth/components/LoginPage'), 'LoginPage')
const RegisterPage = named(() => import('@/features/auth/components/RegisterPage'), 'RegisterPage')
const CandidateDashboard = named(
  () => import('@/features/dashboard/components/CandidateDashboard'),
  'CandidateDashboard',
)
const RecruiterDashboard = named(
  () => import('@/features/dashboard/components/RecruiterDashboard'),
  'RecruiterDashboard',
)
const JobDetailPage = named(
  () => import('@/features/jobs/components/JobDetailPage'),
  'JobDetailPage',
)
const PostJobPage = named(() => import('@/features/jobs/components/PostJobPage'), 'PostJobPage')

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, staleTime: 30_000 },
  },
})

function DashboardRouter() {
  const { user } = useAuth()
  if (user?.role === 'recruiter') return <RecruiterDashboard />
  return <CandidateDashboard />
}

function AppRoutes() {
  return (
    <Suspense
      fallback={
        <div role="status" className="p-8 text-center text-sm text-ink/60">
          Loading…
        </div>
      }
    >
      <Routes>
        <Route path="/" element={<Navigate to="/jobs" replace />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/jobs" element={<JobsListPage />} />
        <Route path="/jobs/:jobId" element={<JobDetailPage />} />
        <Route
          path="/post-job"
          element={
            <ProtectedRoute role="recruiter">
              <PostJobPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/dashboard"
          element={
            <ProtectedRoute>
              <DashboardRouter />
            </ProtectedRoute>
          }
        />
        <Route path="*" element={<Navigate to="/jobs" replace />} />
      </Routes>
    </Suspense>
  )
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <a
            href="#main"
            className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-2 focus:z-50 focus:rounded-md focus:bg-ink focus:px-3 focus:py-2 focus:text-sm focus:text-paper"
          >
            Skip to content
          </a>
          <Navbar />
          <main id="main">
            <AppRoutes />
          </main>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  )
}
