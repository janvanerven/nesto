import { UserManager, type User } from 'oidc-client-ts'
import { oidcSettings } from './config'

let manager: UserManager | null = null

/**
 * The one UserManager, shared with the provider. Made at first use, not when
 * this file is loaded: which provider it talks to is asked of the backend
 * first (loadSignIn() has run before the app is shown, see main.tsx).
 *
 * Renewing a sign-in goes through it directly, because
 * useAuth().signinSilent() swallows every failure and answers null: a sign-in
 * that has really ended (the refresh token is gone) then looks like nothing
 * happened, and nobody is sent to the login page.
 */
export function userManager(): UserManager {
  manager ??= new UserManager(oidcSettings())
  return manager
}

/** Renews the sign-in. Throws when it can't; the provider hears of the new user by itself. */
export async function renewSession(): Promise<User> {
  const user = await userManager().signinSilent()
  if (!user) throw new Error('Silent renewal gave no user')
  return user
}
