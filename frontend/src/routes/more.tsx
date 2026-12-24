import { createFileRoute, Navigate, Link } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { Cake, CircleDollarSign, ContactRound, CreditCard, Folder, Settings, Utensils, type LucideIcon } from 'lucide-react'
import { Card } from '@/components/ui'
import { useSekuraConnection } from '@/api/sekura'
import { CelesteRow } from '@/components/assistant/celeste-panel'
import { useCelesteOrigin } from '@/api/links'

export const Route = createFileRoute('/more')({
  component: MorePage,
})

type MoreItem = {
  to: '/meals' | '/expenses' | '/cards' | '/documents' | '/contacts' | '/birthdays' | '/settings'
  label: string
  description: string
  icon: LucideIcon
}

const allItems: MoreItem[] = [
  { to: '/meals', label: 'Meals', description: 'Plan the week and shop for it', icon: Utensils },
  { to: '/expenses', label: 'Expenses', description: 'Who paid what and who owes whom', icon: CircleDollarSign },
  { to: '/cards', label: 'Loyalty Cards', description: 'Store and scan your loyalty cards', icon: CreditCard },
  { to: '/documents', label: 'Documents', description: 'Browse files and folders via Sekura', icon: Folder },
  { to: '/contacts', label: 'Contacts', description: 'Addresses and the people who live there', icon: ContactRound },
  { to: '/birthdays', label: 'Birthdays', description: 'Never forget a birthday', icon: Cake },
  { to: '/settings', label: 'Settings', description: 'Profile, household, and preferences', icon: Settings },
]

function MorePage() {
  const auth = useAuth()
  const celesteOrigin = useCelesteOrigin()
  // Prefetch connection status on mount — avoids flash of Documents item
  const { data: connection, isLoading: connectionLoading } = useSekuraConnection()

  if (!auth.user) return <Navigate to="/login" />

  // While loading, hide Documents entirely rather than flash it in then out.
  // Once the query resolves, show Documents only if Sekura is configured.
  const items = allItems.filter((item) => {
    if (item.to === '/documents') {
      if (connectionLoading) return false
      return connection?.configured === true && connection.available !== false
    }
    return true
  })

  return (
    <div className="pb-4">
      <h1 className="text-2xl font-bold text-text mt-2 mb-4">More</h1>
      {celesteOrigin && <CelesteRow className="mb-4" />}
      <div className="space-y-2">
        {items.map((item) => (
          <Link key={item.to} to={item.to}>
            <Card interactive className="flex items-center gap-4">
              <span className="mark"><item.icon size={20} strokeWidth={1.75} aria-hidden="true" /></span>
              <div>
                <p className="font-semibold text-text">{item.label}</p>
                <p className="text-sm text-text-muted">{item.description}</p>
              </div>
            </Card>
          </Link>
        ))}
      </div>
    </div>
  )
}
