import { createRootRoute, Navigate, Outlet, useLocation } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { useEffect, useRef, useState } from 'react'
import { isNetworkFailure, setTokenGetter, setTokenRefresher, setSessionExpiredHandler } from '@/api/client'
import { OfflineBanner } from '@/offline/offline-banner'
import { claimCacheFor } from '@/offline/query-client'
import { useWarmCache } from '@/offline/warm-cache'
import { BottomNav } from '@/components/layout/bottom-nav'
import { Toaster } from '@/components/ui'
import { CelesteSheet } from '@/components/assistant/celeste-panel'
import { useCelesteOrigin } from '@/api/links'
import { renewSession } from '@/auth/manager'
import { rememberPage, signedIn } from '@/auth/straight'
import { deviceTimezone, useHouseholds, useUpdateHousehold } from '@/api/households'
import { useLiveUpdates } from '@/live/use-live-updates'
import '@/stores/theme-store'
import { CircleAlert } from 'lucide-react'

function GlobalError({ error, reset }: { error: Error; reset: () => void }) {
  return (
    <div className="min-h-dvh bg-background flex items-center justify-center p-6">
      <div className="text-center max-w-sm">
        <CircleAlert size={32} strokeWidth={1.75} aria-hidden="true" className="mx-auto mb-4 text-error" />
        <h1 className="text-xl font-bold text-text mb-2">Something went wrong</h1>
        <p className="text-sm text-text-muted mb-6">{error.message || 'An unexpected error occurred.'}</p>
        <button
          onClick={reset}
          className="px-6 py-2.5 rounded-xl bg-primary text-on-primary font-medium text-sm"
        >
          Try again
        </button>
      </div>
    </div>
  )
}

export const Route = createRootRoute({
  component: RootComponent,
  errorComponent: GlobalError,
})

const SHELL_EXCLUDED = ['/login', '/callback', '/onboarding', '/setup']

function FullScreenLoading() {
  return (
    <div className="min-h-[60dvh] flex items-center justify-center">
      <div className="text-primary text-xl font-bold animate-pulse">Loading...</div>
    </div>
  )
}

/**
 * The single place that decides "does this user have a household yet?".
 *
 * Pages below it can rely on the households query being loaded. Only a
 * successful, empty answer sends someone to onboarding: while the request is
 * still loading we wait, and if it failed we say so. Treating "not loaded" as
 * "no household" used to bounce every reload and deep link back to Home, and
 * showed onboarding to existing users whenever the request failed.
 */
/**
 * Households created before time zones existed sit on the "UTC" default, which
 * nobody chose. Adopt this device's zone once so reminders stop running on UTC.
 * A deliberate UTC choice is stored as "Etc/UTC" and is left alone.
 */
function AdoptTimezone({ householdId, timezone }: { householdId: string; timezone: string }) {
  const update = useUpdateHousehold(householdId)
  const attempted = useRef(false)
  useEffect(() => {
    const device = deviceTimezone()
    if (timezone !== 'UTC' || !device || device === 'UTC' || attempted.current) return
    attempted.current = true
    update.mutate({ timezone: device })
  }, [timezone, update])
  return null
}

function HouseholdGate() {
  const { data: households, isError, isFetching, refetch } = useHouseholds()
  useLiveUpdates(households?.[0]?.id)
  useWarmCache(households?.[0]?.id)

  if (households) {
    if (households.length === 0) return <Navigate to="/onboarding" />
    return (
      <>
        <AdoptTimezone householdId={households[0].id} timezone={households[0].timezone} />
        <Outlet />
      </>
    )
  }
  if (isError) {
    return (
      <div className="min-h-[60dvh] flex items-center justify-center p-6">
        <div className="text-center max-w-sm">
          <h1 className="text-xl font-bold text-text mb-2">Can't reach Nesto</h1>
          <p className="text-sm text-text-muted mb-6">
            Your household couldn't be loaded. Check your connection and try again.
          </p>
          <button
            onClick={() => refetch()}
            disabled={isFetching}
            className="px-6 py-2.5 rounded-xl bg-primary text-on-primary font-medium text-sm disabled:opacity-60"
          >
            {isFetching ? 'Trying...' : 'Try again'}
          </button>
        </div>
      </div>
    )
  }
  return <FullScreenLoading />
}

function RootComponent() {
  const auth = useAuth()
  const celesteOrigin = useCelesteOrigin()
  const location = useLocation()
  const [isRenewing, setIsRenewing] = useState(false)
  const renewAttempted = useRef(false)
  const leaving = useRef(false)

  // Try silent renewal when returning with an expired access token
  // (automaticSilentRenew only handles *expiring* tokens, not already-expired ones)
  useEffect(() => {
    if (auth.user?.expired && !auth.isLoading && !renewAttempted.current) {
      renewAttempted.current = true
      setIsRenewing(true)
      renewSession()
        .catch((err: unknown) => {
          // Renewal failed — user must log in again. Log why, so field
          // reports of unexpected logouts are diagnosable.
          const hasRefreshToken = !!auth.user?.refresh_token
          console.error(
            `[auth] silent renewal failed (stored refresh_token: ${hasRefreshToken})`,
            err,
          )
          // Offline: keep the stored session and show saved data; the next
          // request renews it once there is a connection. Otherwise the
          // sign-in has really ended.
          if (isNetworkFailure(err)) return
          rememberPage()
          void auth.removeUser()
        })
        .finally(() => setIsRenewing(false))
    }
    if (auth.isAuthenticated) {
      renewAttempted.current = false
      signedIn()
    }
    // No stored user at all after init: either first visit or the browser
    // evicted localStorage (e.g. Safari ITP) — log to tell the two apart.
    if (!auth.isLoading && !auth.user && !renewAttempted.current) {
      console.warn('[auth] no stored OIDC user found — fresh visit or storage was evicted')
    }
  }, [auth.user, auth.user?.expired, auth.isAuthenticated, auth.isLoading, auth.removeUser])

  // Data saved on this device belongs to one person
  const userId = auth.user?.profile.sub
  useEffect(() => {
    if (userId) claimCacheFor(userId)
  }, [userId])

  useEffect(() => {
    setTokenGetter(() => auth.user?.access_token)
    // Not auth.signinSilent(): that one answers null when renewal fails, so a
    // sign-in that has ended was never noticed and the request kept being retried.
    setTokenRefresher(async () => (await renewSession()).access_token)
    setSessionExpiredHandler(() => {
      // Nobody is signed in any more: a late request must not undo signing out.
      // And once is enough: every request that was waiting ends up here.
      if (!auth.user || leaving.current) return
      leaving.current = true
      rememberPage()
      // Fails when the provider is away or not set up: the sign-in page says so
      auth.signinRedirect().catch(() => window.location.assign('/login')).finally(() => {
        leaving.current = false
      })
    })
  }, [auth.user, auth.signinRedirect])

  // Show loading during initial auth or silent renewal
  if (auth.isLoading || isRenewing) {
    return (
      <div className="min-h-dvh flex items-center justify-center bg-background">
        <div className="text-primary text-xl font-bold animate-pulse">Loading...</div>
      </div>
    )
  }

  // A stored session counts as signed in even when its token has expired:
  // offline it cannot be renewed, and the saved data is still theirs to see.
  const showShell = !SHELL_EXCLUDED.includes(location.pathname) && !!auth.user

  if (!showShell) {
    return (
      <>
        <Outlet />
        <Toaster />
      </>
    )
  }

  return (
    <div className="min-h-dvh bg-background pb-20">
      <OfflineBanner />
      <main className="max-w-lg mx-auto px-4 pt-4">
        <HouseholdGate />
      </main>
      <BottomNav />
      {celesteOrigin && <CelesteSheet origin={celesteOrigin} />}
      <Toaster />
    </div>
  )
}
