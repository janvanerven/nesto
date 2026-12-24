import { createFileRoute, Navigate, useNavigate } from '@tanstack/react-router'
import { Button } from '@/components/ui'
import { ServerSettings } from '@/components/settings/server-settings'
import { endSetupSession, setupToken } from '@/auth/setup-session'

export const Route = createFileRoute('/setup')({
  component: SetupPage,
})

/**
 * Where the backup code leads: the settings of Nesto as a whole, and nothing
 * of anyone's household. A set-up session is not a person.
 */
function SetupPage() {
  const navigate = useNavigate()
  if (!setupToken()) return <Navigate to="/login" />

  const leave = () => {
    endSetupSession()
    void navigate({ to: '/login' })
  }

  return (
    <main className="min-h-dvh bg-background">
      <div className="max-w-lg mx-auto px-4 pt-6 pb-10">
        <h1 className="text-2xl font-bold text-text">Set up Nesto</h1>
        <p className="text-sm text-text-muted mt-2">
          You signed in with the backup code. That opens these settings and nothing else. Set up single sign-on
          last: once it is saved, the code stops working and you sign in as yourself.
        </p>
        <ServerSettings setup />
        <Button variant="secondary" className="w-full" onClick={leave}>
          Done
        </Button>
      </div>
    </main>
  )
}
