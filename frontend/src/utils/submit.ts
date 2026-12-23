/**
 * Run `onSuccess` only once a submit handler has actually succeeded.
 *
 * Sheets hand their values to a parent `onSubmit` that usually awaits a
 * mutation. Resetting the form straight after calling it wiped the user's
 * input when the request failed. The failure itself is reported by the global
 * mutation error toast (see main.tsx), so it is swallowed here.
 */
export function afterSubmit(result: void | Promise<unknown>, onSuccess?: () => void): void {
  Promise.resolve(result).then(
    () => onSuccess?.(),
    () => {},
  )
}
