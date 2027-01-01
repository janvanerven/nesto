import { useEffect, useState, type FormEvent } from 'react'
import { createFileRoute, Navigate, useNavigate } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { motion } from 'framer-motion'
import { LogIn } from 'lucide-react'
import { Button, Input, Mascot } from '@/components/ui'
import { signInConfirmed, signInReady } from '@/auth/config'
import { userManager } from '@/auth/manager'
import { CodeError, signInWithCode } from '@/auth/setup-session'
import { goStraight } from '@/auth/straight'

/** Why signing in brought nobody back, see callback.tsx. */
const PROBLEMS = {
  refused: 'You are not signed in. Signing in was stopped, or your account may not use Nesto.',
  failed: 'Signing in did not work. Try again in a moment.',
}
const NO_ANSWER = 'The sign-in provider did not answer. Try again in a moment.'

export const Route = createFileRoute('/login')({
  validateSearch: (search: Record<string, unknown>): { error?: keyof typeof PROBLEMS } =>
    search.error === 'refused' || search.error === 'failed' ? { error: search.error } : {},
  component: LoginPage,
})

function LoginPage() {
  const auth = useAuth()
  const ready = signInReady()
  const { error } = Route.useSearch()
  const [problem, setProblem] = useState(error ? PROBLEMS[error] : '')
  const [leaving, setLeaving] = useState(false)

  // Somebody the provider still knows presses nothing. Once: see straight.ts
  const straight = ready && !error && !auth.user
  useEffect(() => {
    if (!straight) return
    let here = true
    void signInConfirmed().then((confirmed) => {
      if (!confirmed || !here) return
      const left = goStraight(() => {
        // replace: Back would lead to a page that is only waiting to leave
        userManager().signinRedirect({ redirectMethod: 'replace' }).catch(() => {
          setLeaving(false)
          setProblem(NO_ANSWER)
        })
      })
      if (left) setLeaving(true)
    })
    return () => {
      here = false
    }
  }, [straight])

  if (auth.isAuthenticated) {
    return <Navigate to="/" />
  }

  // Not auth.signinRedirect(): that one answers null when it fails, so nothing was ever said
  const signIn = () => {
    setProblem('')
    userManager().signinRedirect().catch(() => setProblem(NO_ANSWER))
  }

  if (leaving) {
    return (
      <div className="min-h-dvh flex items-center justify-center bg-background">
        <div className="text-primary text-xl font-bold animate-pulse">Loading...</div>
      </div>
    )
  }

  return (
    <div className="min-h-dvh flex flex-col items-center justify-center px-6 py-10 bg-background">
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6 }}
        className="text-center w-full max-w-xs"
      >
        <Mascot who="beatrice" size={132} className="mx-auto mb-6" />
        <h1 className="text-[32px] font-bold text-primary mb-1">Nesto</h1>
        <p className="text-base text-text-muted mb-10">There’s always room for one more.</p>

        {ready && (
          <Button size="lg" className="w-full" onClick={signIn}>
            <LogIn size={18} strokeWidth={1.75} aria-hidden="true" />
            Sign in
          </Button>
        )}
        {problem && <p role="alert" className="text-[13px] text-error mt-3">{problem}</p>}

        {/* The backup code is the way in only until single sign-on is set up */}
        {!ready && <CodeForm />}
      </motion.div>
    </div>
  )
}

function CodeForm() {
  const navigate = useNavigate()
  const [code, setCode] = useState('')
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!code.trim()) return setProblem('Enter the backup code.')
    setProblem('')
    setBusy(true)
    try {
      await signInWithCode(code.trim())
      await navigate({ to: '/setup' })
    } catch (e) {
      setProblem(e instanceof CodeError ? e.message : 'Not signed in. Try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="text-left" noValidate>
      <p className="text-sm text-text-muted mb-4">
        Single sign-on is not set up yet. Sign in with the backup code to set it up. The code is in Nesto’s
        log, and new after every start.
      </p>
      <Input
        label="Backup code"
        value={code}
        onChange={(e) => setCode(e.target.value)}
        autoComplete="off"
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        error={problem || undefined}
        className="font-mono"
      />
      <Button type="submit" size="lg" className="w-full mt-4" disabled={busy}>
        {busy ? 'Checking…' : 'Sign in with the code'}
      </Button>
    </form>
  )
}
