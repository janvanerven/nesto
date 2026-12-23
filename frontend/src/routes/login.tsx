import { createFileRoute, Navigate } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { motion } from 'framer-motion'
import { LogIn } from 'lucide-react'
import { Button, Mascot } from '@/components/ui'

export const Route = createFileRoute('/login')({
  component: LoginPage,
})

function LoginPage() {
  const auth = useAuth()

  if (auth.isAuthenticated) {
    return <Navigate to="/" />
  }

  return (
    <div className="min-h-dvh flex flex-col items-center justify-center px-6 bg-background">
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6 }}
        className="text-center"
      >
        <Mascot who="beatrice" size={132} className="mx-auto mb-6" />
        <h1 className="text-[32px] font-bold text-primary mb-1">Nesto</h1>
        <p className="text-base text-text-muted mb-10">There’s always room for one more.</p>

        <Button size="lg" className="w-full max-w-xs" onClick={() => auth.signinRedirect()}>
          <LogIn size={18} strokeWidth={1.75} aria-hidden="true" />
          Sign in
        </Button>
      </motion.div>
    </div>
  )
}
