import { createFileRoute, Navigate, useNavigate } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { motion, AnimatePresence } from 'framer-motion'
import { useState } from 'react'
import { Button, Card, Input } from '@/components/ui'
import { clearPendingInvite, pendingInvite, useCreateHousehold, useHouseholds, useJoinHousehold } from '@/api/households'
import { useCurrentUser, useUpdateUser } from '@/api/user'
import bas from '@/assets/mascots/bas-figure.webp'

export const Route = createFileRoute('/onboarding')({
  component: OnboardingPage,
})

function OnboardingPage() {
  const auth = useAuth()
  const { data: households, isLoading: loadingHouseholds, isError, refetch } = useHouseholds()
  const { data: user, isLoading: loadingUser } = useCurrentUser()
  const [mode, setMode] = useState<'name' | 'choose' | 'create' | 'join'>('name')
  const invited = pendingInvite() !== ''

  if (!auth.user) return <Navigate to="/login" />
  if (loadingHouseholds || loadingUser) return <LoadingScreen />
  if (households && households.length > 0) return <Navigate to="/" />
  if (!households && isError) {
    return (
      <div className="min-h-dvh flex flex-col items-center justify-center px-6 text-center">
        <h1 className="text-xl font-bold text-text mb-2">Can't reach Nesto</h1>
        <p className="text-sm text-text-muted mb-6">Check your connection and try again.</p>
        <Button onClick={() => refetch()}>Try again</Button>
      </div>
    )
  }

  // Skip name step if user already has a first name
  // ...and go straight to joining when they arrived through an invite link
  const afterName = invited ? 'join' : 'choose'
  const effectiveMode = mode === 'name' && user?.first_name ? afterName : mode

  return (
    <div className="min-h-dvh flex flex-col items-center justify-center px-6">
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        className="w-full max-w-sm"
      >
        <AnimatePresence mode="wait">
          {effectiveMode === 'name' && (
            <FirstNameStep key="name" onComplete={() => setMode(afterName)} />
          )}
          {effectiveMode === 'choose' && (
            <HouseholdStep key="choose" onSelect={setMode} />
          )}
          {effectiveMode === 'create' && (
            <CreateHousehold key="create" onBack={() => setMode('choose')} />
          )}
          {effectiveMode === 'join' && (
            <JoinHousehold key="join" onBack={() => setMode('choose')} />
          )}
        </AnimatePresence>
      </motion.div>
    </div>
  )
}

function FirstNameStep({ onComplete }: { onComplete: () => void }) {
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const updateUser = useUpdateUser()

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!name.trim()) return
    setError('')
    try {
      await updateUser.mutateAsync({ first_name: name.trim() })
      onComplete()
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.')
    }
  }

  return (
    <motion.form
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0, x: -20 }}
      onSubmit={handleSubmit}
      className="flex flex-col gap-4"
    >
      <img src={bas} alt="" className="h-36 w-auto self-start" />
      <p className="eyebrow">Bas</p>
      <h1 className="text-2xl font-bold text-text -mt-2">Welcome to Nesto</h1>
      <p className="text-text-muted mb-2">One small job first. What should we call you?</p>
      <Input
        label="Your first name"
        placeholder="e.g. Jan"
        value={name}
        onChange={(e) => setName(e.target.value)}
        autoFocus
      />
      <Button type="submit" disabled={!name.trim() || updateUser.isPending}>
        {updateUser.isPending ? 'Saving...' : 'Continue'}
      </Button>
      {error && <p className="text-sm text-error text-center">{error}</p>}
    </motion.form>
  )
}

function HouseholdStep({ onSelect }: { onSelect: (m: 'create' | 'join') => void }) {
  return (
    <motion.div
      initial={{ opacity: 0, x: 20 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0 }}
    >
      <img src={bas} alt="" className="h-36 w-auto mb-4" />
      <p className="eyebrow mb-2">Bas</p>
      <h1 className="text-2xl font-bold text-text mb-1">Let’s set up your home</h1>
      <p className="text-text-muted mb-6">Start a new household, or join one you were invited to.</p>
      <div className="flex flex-col gap-3">
        <Card interactive onClick={() => onSelect('create')}>
          <p className="font-bold text-text">Create a new household</p>
          <p className="text-sm text-text-muted mt-1">Start fresh and invite others</p>
        </Card>
        <Card interactive onClick={() => onSelect('join')}>
          <p className="font-bold text-text">Join with an invite code</p>
          <p className="text-sm text-text-muted mt-1">Someone shared a code with you</p>
        </Card>
      </div>
    </motion.div>
  )
}

function CreateHousehold({ onBack }: { onBack: () => void }) {
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const createMutation = useCreateHousehold()
  const navigate = useNavigate()

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!name.trim()) return
    setError('')
    try {
      await createMutation.mutateAsync(name.trim())
      navigate({ to: '/' })
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.')
    }
  }

  return (
    <motion.form
      initial={{ opacity: 0, x: 20 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: -20 }}
      onSubmit={handleSubmit}
      className="flex flex-col gap-4"
    >
      <Input
        label="Household name"
        placeholder="e.g. The Smith Home"
        value={name}
        onChange={(e) => setName(e.target.value)}
        autoFocus
      />
      <Button type="submit" disabled={!name.trim() || createMutation.isPending}>
        {createMutation.isPending ? 'Creating...' : 'Create household'}
      </Button>
      <Button variant="ghost" type="button" onClick={onBack}>
        Back
      </Button>
      {error && <p className="text-sm text-error text-center">{error}</p>}
    </motion.form>
  )
}

function JoinHousehold({ onBack }: { onBack: () => void }) {
  const [code, setCode] = useState(pendingInvite)
  const [error, setError] = useState('')
  const joinMutation = useJoinHousehold()
  const fromLink = pendingInvite() !== '' && code === pendingInvite()
  const navigate = useNavigate()

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!code.trim()) return
    setError('')
    try {
      await joinMutation.mutateAsync(code.trim())
      clearPendingInvite()
      navigate({ to: '/' })
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.')
    }
  }

  return (
    <motion.form
      initial={{ opacity: 0, x: 20 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: -20 }}
      onSubmit={handleSubmit}
      className="flex flex-col gap-4"
    >
      {fromLink && (
        <div>
          <h1 className="text-2xl font-bold text-text mb-1">You’re invited</h1>
          <p className="text-text-muted">Join the household you were invited to.</p>
        </div>
      )}
      <Input
        label="Invite code"
        placeholder="e.g. ABCDE-FGHJK"
        autoCapitalize="characters"
        autoComplete="off"
        value={code}
        onChange={(e) => setCode(e.target.value)}
        autoFocus
      />
      <Button type="submit" disabled={!code.trim() || joinMutation.isPending}>
        {joinMutation.isPending ? 'Joining...' : 'Join household'}
      </Button>
      <Button variant="ghost" type="button" onClick={onBack}>
        Back
      </Button>
      {error && <p className="text-sm text-error text-center">{error}</p>}
    </motion.form>
  )
}

function LoadingScreen() {
  return (
    <div className="min-h-dvh flex items-center justify-center">
      <div className="text-primary text-xl font-bold animate-pulse">Loading...</div>
    </div>
  )
}
