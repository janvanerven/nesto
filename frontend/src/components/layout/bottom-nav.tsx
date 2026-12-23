import { Link, useRouterState } from '@tanstack/react-router'
import { motion } from 'framer-motion'
import { CalendarDays, House, LayoutGrid, ListChecks, Pin, ShoppingBasket } from 'lucide-react'

const MORE_PATHS = ['/cards', '/settings', '/documents', '/birthdays', '/contacts', '/meals', '/expenses']

const tabs = [
  { to: '/' as const, label: 'Home', icon: House },
  { to: '/tasks' as const, label: 'Reminders', icon: ListChecks },
  { to: '/calendar' as const, label: 'Calendar', icon: CalendarDays },
  { to: '/lists' as const, label: 'Lists', icon: ShoppingBasket },
  { to: '/notices' as const, label: 'Board', icon: Pin },
  { to: '/more' as const, label: 'More', icon: LayoutGrid },
]

export function BottomNav() {
  const routerState = useRouterState()
  const currentPath = routerState.location.pathname

  return (
    <nav className="fixed bottom-0 left-0 right-0 bg-background border-t border-line pb-[env(safe-area-inset-bottom)]">
      <div className="flex items-center justify-around h-16 max-w-lg mx-auto">
        {tabs.map((tab) => {
          const isActive = currentPath === tab.to
            || (tab.to !== '/' && currentPath.startsWith(tab.to))
            || (tab.to === '/more' && MORE_PATHS.some(p => currentPath.startsWith(p)))
          return (
            <Link
              key={tab.to}
              to={tab.to}
              className="flex flex-col items-center gap-1 px-2 py-2 relative"
            >
              {isActive && (
                <motion.div
                  layoutId="nav-indicator"
                  className="absolute top-0 w-8 h-0.5 bg-primary"
                  transition={{ type: 'spring', stiffness: 500, damping: 30 }}
                />
              )}
              <tab.icon size={22} strokeWidth={1.75} aria-hidden="true" className={isActive ? 'text-primary' : 'text-text-muted'} />
              <span className={`text-xs ${isActive ? 'font-bold' : ''} ${isActive ? 'text-primary' : 'text-text-muted'}`}>
                {tab.label}
              </span>
            </Link>
          )
        })}
      </div>
    </nav>
  )
}
