import { useState, type FormEvent } from 'react'
import { createFileRoute, Navigate, useNavigate } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { motion } from 'framer-motion'
import { LogIn } from 'lucide-react'
import { Button, Input, Mascot } from '@/components/ui'
import { signInReady } from '@/auth/config'
import { CodeError, signInWithCode } from '@/auth/setup-session'

export const Route = createFileRoute('/login')({
  component: LoginPage,
})

function LoginPage() {
  const auth = useAuth()
  const ready = signInReady()
  const [problem, setProblem] = useState('')
  // The code is the only way in until single sign-on is set up; after that it stays one tap away
  const [withCode, setWithCode] = useState(!ready)

  if (auth.isAuthenticated) {
    return <Navigate to="/" />
  }

  const signIn = () => {
    setProblem('')
    auth.signinRedirect().catch(() => {
      setProblem('The sign-in provider did not answer. Try again in a moment.')
    })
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

        {withCode ? (
          <CodeForm firstTime={!ready} />
        ) : (
          <button type="button" className="text-sm text-text-muted underline mt-6" onClick={() => setWithCode(true)}>
            Use the backup code
          </button>
        )}
      </motion.div>
    </div>
  )
}

function CodeForm({ firstTime }: { firstTime: boolean }) {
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
    <form onSubmit={submit} className={`text-left ${firstTime ? '' : 'mt-8 pt-6 border-t border-line'}`} noValidate>
      <p className="text-sm text-text-muted mb-4">
        {firstTime
          ? 'Single sign-on is not set up yet. Sign in with the backup code to set it up. The code is in Nesto’s log, and new after every start.'
          : 'The backup code opens the settings of Nesto, for when single sign-on does not work. It is in Nesto’s log, and new after every start.'}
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
      <Button type="submit" size="lg" variant={firstTime ? 'primary' : 'secondary'} className="w-full mt-4" disabled={busy}>
        {busy ? 'Checking…' : 'Sign in with the code'}
      </Button>
    </form>
  )
}
