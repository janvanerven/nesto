import { createFileRoute, Navigate } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'

export const Route = createFileRoute('/callback')({
  component: CallbackPage,
})

function CallbackPage() {
  const auth = useAuth()

  if (auth.isLoading) {
    return (
      <div className="min-h-dvh flex items-center justify-center">
        <div className="text-primary text-xl font-bold animate-pulse">Loading...</div>
      </div>
    )
  }

  if (auth.isAuthenticated) {
    // provider.tsx has already put the page that was asked for in the address; it may still be loading
    return window.location.pathname === '/callback' ? <Navigate to="/" /> : null
  }

  // The sign-in page says so, and waits
  const answer = new URLSearchParams(window.location.search)
  if (!answer.has('error') && !answer.has('code')) return <Navigate to="/login" replace />
  return <Navigate to="/login" search={{ error: answer.get('error') === 'access_denied' ? 'refused' : 'failed' }} replace />
}
