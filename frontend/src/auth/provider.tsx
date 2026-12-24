import { AuthProvider as OidcProvider } from 'react-oidc-context'
import { type ReactNode } from 'react'
import { oidcSettings } from './config'

// Made once: loadSignIn() has run before the app is shown (see main.tsx)
let settings: ReturnType<typeof oidcSettings> | null = null

export function AuthProvider({ children }: { children: ReactNode }) {
  settings ??= oidcSettings()
  return (
    <OidcProvider
      {...settings}
      onSigninCallback={() => {
        // Remove the code/state from the URL after login
        window.history.replaceState({}, document.title, window.location.pathname)
      }}
    >
      {children}
    </OidcProvider>
  )
}
