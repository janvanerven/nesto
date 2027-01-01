import { AuthProvider as OidcProvider } from 'react-oidc-context'
import { type ReactNode } from 'react'
import { userManager } from './manager'
import { wantedPage } from './straight'

export function AuthProvider({ children }: { children: ReactNode }) {
  return (
    <OidcProvider
      userManager={userManager()}
      onSigninCallback={() => {
        // On to the page that was asked for, without the code and state of signing in. The router follows.
        window.history.replaceState({}, document.title, wantedPage() ?? '/')
      }}
    >
      {children}
    </OidcProvider>
  )
}
