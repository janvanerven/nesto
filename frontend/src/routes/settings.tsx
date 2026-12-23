import { clearLocalData } from '@/offline/query-client'
import { createFileRoute, Navigate } from '@tanstack/react-router'
import { useAuth } from 'react-oidc-context'
import { useCurrentUser, useIntegrations, useUpdateUser } from '@/api/user'
import { deviceTimezone, useHouseholds, useUpdateHousehold } from '@/api/households'
import { Avatar, Button, Card, Input } from '@/components/ui'
import { InviteSection, MembersSection } from '@/components/settings/household-members'
import { useState, useRef, useEffect, useMemo } from 'react'
import { useThemeStore } from '@/stores/theme-store'
import {
  useCalendarConnections,
  useUpdateCalendarConnection,
  useDeleteCalendarConnection,
  useTriggerSync,
  useFeedToken,
  useRegenerateFeedToken,
} from '@/api/calendar-sync'
import { AddCalendarSheet } from '@/components/calendar/add-calendar-sheet'
import {
  useSekuraConnection,
  useSaveSekuraKey,
  useDeleteSekuraKey,
  useTestSekuraConnection,
} from '@/api/sekura'
import {
  getCurrentPushSubscription,
  subscribeToPush,
  useSavePushSubscription,
  useDeletePushSubscription,
  recordPushDismissal,
} from '@/api/push'
import { AssistantSettings } from '@/components/settings/assistant-settings'
import { PushPermissionSheet } from '@/components/settings/push-permission-sheet'

export const Route = createFileRoute('/settings')({
  component: SettingsPage,
})

function resizeImage(file: File, maxSize: number): Promise<string> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    const blobUrl = URL.createObjectURL(file)
    img.onload = () => {
      URL.revokeObjectURL(blobUrl)
      const canvas = document.createElement('canvas')
      canvas.width = maxSize
      canvas.height = maxSize
      const ctx = canvas.getContext('2d')!
      const min = Math.min(img.width, img.height)
      const sx = (img.width - min) / 2
      const sy = (img.height - min) / 2
      ctx.drawImage(img, sx, sy, min, min, 0, 0, maxSize, maxSize)
      resolve(canvas.toDataURL('image/jpeg', 0.85))
    }
    img.onerror = () => {
      URL.revokeObjectURL(blobUrl)
      reject(new Error('Failed to load image'))
    }
    img.src = blobUrl
  })
}

function SettingsPage() {
  const auth = useAuth()
  const { data: user } = useCurrentUser()
  const { data: households } = useHouseholds()

  if (!auth.user) return <Navigate to="/login" />

  const household = households?.[0]

  return (
    <div className="pb-4">
      <h1 className="text-2xl font-extrabold text-text mt-2 mb-6">Settings</h1>

      {/* Profile */}
      <Card className="mb-4">
        <div className="flex items-center gap-4 mb-4">
          <AvatarUpload
            name={user?.display_name || '?'}
            src={user?.avatar_url}
          />
          <div>
            <p className="font-bold text-lg text-text">{user?.first_name || user?.display_name}</p>
            <p className="text-sm text-text-muted">{user?.email}</p>
          </div>
        </div>
        <EditNameSection currentName={user?.first_name || ''} />
      </Card>

      {/* Household */}
      {household && (
        <Card className="mb-4">
          <h2 className="font-bold text-text mb-3">Household</h2>
          <EditHouseholdNameSection householdId={household.id} currentName={household.name} />
          <TimezoneSection householdId={household.id} timezone={household.timezone} />
          <CurrencySection householdId={household.id} currency={household.currency} />
          <MembersSection household={household} currentUserId={user?.id} />
          <InviteSection household={household} currentUserId={user?.id} />
        </Card>
      )}

      {/* Calendar Sync */}
      {household && (
        <Card className="mb-4">
          <h2 className="font-bold text-text mb-3">Calendar Sync</h2>
          <CalendarSyncSection householdId={household.id} />
        </Card>
      )}

      {/* Document Storage */}
      <Card className="mb-4">
        <h2 className="font-bold text-text mb-3">Document Storage</h2>
        <SekuraSection />
      </Card>

      {/* Assistant */}
      {household && (
        <Card className="mb-4">
          <h2 className="font-bold text-text mb-3">Assistant</h2>
          <AssistantSettings householdId={household.id} />
        </Card>
      )}

      {/* Notifications */}
      <Card className="mb-4">
        <h2 className="font-bold text-text mb-3">Notifications</h2>
        <NotificationsSection
          dailyEnabled={user?.email_digest_daily ?? false}
          weeklyEnabled={user?.email_digest_weekly ?? false}
          remindersTasksEnabled={user?.reminders_tasks ?? true}
          remindersEventsEnabled={user?.reminders_events ?? true}
        />
      </Card>

      {/* Appearance */}
      <Card className="mb-4">
        <h2 className="font-bold text-text mb-3">Appearance</h2>
        <ThemeToggle />
      </Card>

      {/* Sign out */}
      <Button variant="ghost" className="w-full" onClick={() => void clearLocalData().finally(() => auth.signoutRedirect())}>
        Sign out
      </Button>
    </div>
  )
}

function AvatarUpload({ name, src }: { name: string; src?: string | null }) {
  const fileRef = useRef<HTMLInputElement>(null)
  const updateUser = useUpdateUser()
  const [error, setError] = useState('')

  const handleFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setError('')
    try {
      const dataUrl = await resizeImage(file, 256)
      if (dataUrl.length > 150_000) {
        setError('Image too large')
        return
      }
      await updateUser.mutateAsync({ avatar_url: dataUrl })
    } catch {
      setError('Upload failed')
    }
    e.target.value = ''
  }

  return (
    <div>
      <button
        type="button"
        className="relative shrink-0"
        onClick={() => fileRef.current?.click()}
      >
        <Avatar name={name} src={src} size="lg" />
        <span className="absolute bottom-0 right-0 bg-primary text-white rounded-full w-6 h-6 flex items-center justify-center text-xs shadow-md">
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor" className="w-3.5 h-3.5">
            <path fillRule="evenodd" d="M1 8a2 2 0 012-2h.93a2 2 0 001.664-.89l.812-1.22A2 2 0 018.07 3h3.86a2 2 0 011.664.89l.812 1.22A2 2 0 0016.07 6H17a2 2 0 012 2v7a2 2 0 01-2 2H3a2 2 0 01-2-2V8zm13.5 3a4.5 4.5 0 11-9 0 4.5 4.5 0 019 0zM10 14a3 3 0 100-6 3 3 0 000 6z" clipRule="evenodd" />
          </svg>
        </span>
        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          className="hidden"
          onChange={handleFile}
        />
      </button>
      {error && <p className="text-xs text-accent mt-1">{error}</p>}
    </div>
  )
}

function CalendarSyncSection({ householdId }: { householdId: string }) {
  const { data: connections = [] } = useCalendarConnections()
  const [showAdd, setShowAdd] = useState(false)

  return (
    <div>
      {connections.length > 0 && (
        <div className="space-y-3 mb-4">
          {connections.map((conn) => (
            <ConnectedCalendarRow key={conn.id} connection={conn} />
          ))}
        </div>
      )}

      <Button variant="secondary" size="sm" onClick={() => setShowAdd(true)}>
        Add calendar
      </Button>

      <div className="mt-4 pt-4 border-t border-text/10">
        <IcsSubscriptionSection />
      </div>

      <AddCalendarSheet open={showAdd} onClose={() => setShowAdd(false)} />
    </div>
  )
}

function ConnectedCalendarRow({ connection }: { connection: import('@/api/calendar-sync').CalendarConnection }) {
  const updateMutation = useUpdateCalendarConnection()
  const deleteMutation = useDeleteCalendarConnection()
  const syncMutation = useTriggerSync()
  const [confirmDelete, setConfirmDelete] = useState(false)

  return (
    <div className="bg-background rounded-xl p-3">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 min-w-0">
          <span
            className="w-3 h-3 rounded-full shrink-0"
            style={{ backgroundColor: connection.color }}
          />
          <div className="min-w-0">
            <p className="text-sm font-medium text-text truncate">{connection.name}</p>
            <p className="text-xs text-text-muted">
              {connection.provider} · {connection.last_synced_at
                ? `Synced ${new Date(connection.last_synced_at).toLocaleString()}`
                : 'Never synced'}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => syncMutation.mutate(connection.id)}
            disabled={syncMutation.isPending}
            className="text-xs text-primary font-medium px-2 py-1"
          >
            {syncMutation.isPending ? '...' : 'Sync'}
          </button>
          <button
            type="button"
            role="switch"
            aria-checked={connection.enabled}
            aria-label={`Toggle ${connection.name}`}
            onClick={() => updateMutation.mutate({ connectionId: connection.id, enabled: !connection.enabled })}
            className={`relative shrink-0 w-9 h-5 rounded-full transition-colors ${connection.enabled ? 'bg-primary' : 'bg-text/15'}`}
          >
            <span className={`absolute top-0.5 left-0.5 w-4 h-4 bg-white rounded-full shadow transition-transform ${connection.enabled ? 'translate-x-4' : 'translate-x-0'}`} />
          </button>
        </div>
      </div>
      {connection.error_count > 0 && connection.last_error && (
        <p className="text-xs text-accent mt-2">{connection.last_error}</p>
      )}
      <div className="mt-2 flex justify-end">
        {confirmDelete ? (
          <div className="flex gap-2">
            <Button size="sm" variant="ghost" onClick={() => setConfirmDelete(false)}>Cancel</Button>
            <Button size="sm" variant="danger" onClick={() => deleteMutation.mutate(connection.id)} disabled={deleteMutation.isPending}>
              {deleteMutation.isPending ? '...' : 'Confirm'}
            </Button>
          </div>
        ) : (
          <button type="button" onClick={() => setConfirmDelete(true)} className="text-xs text-accent font-medium">
            Remove
          </button>
        )}
      </div>
    </div>
  )
}

function IcsSubscriptionSection() {
  const { data: feedToken } = useFeedToken()
  const regenerateMutation = useRegenerateFeedToken()
  const [copied, setCopied] = useState(false)
  const [confirmRegen, setConfirmRegen] = useState(false)

  const handleCopy = async () => {
    if (!feedToken?.url) return
    await navigator.clipboard.writeText(feedToken.url)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <div>
      <p className="text-sm font-medium text-text mb-1">Calendar subscription</p>
      <p className="text-xs text-text-muted mb-2">Subscribe to this URL in your calendar app to see Nesto events.</p>
      {feedToken ? (
        <>
          <div className="bg-background rounded-xl p-3 mb-2">
            <p className="font-mono text-xs text-primary break-all">{feedToken.url}</p>
          </div>
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" onClick={handleCopy}>
              {copied ? 'Copied!' : 'Copy URL'}
            </Button>
            {confirmRegen ? (
              <>
                <Button size="sm" variant="danger" onClick={() => { regenerateMutation.mutate(); setConfirmRegen(false) }}>
                  Confirm
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setConfirmRegen(false)}>
                  Cancel
                </Button>
              </>
            ) : (
              <Button size="sm" variant="ghost" onClick={() => setConfirmRegen(true)}>
                Regenerate
              </Button>
            )}
          </div>
        </>
      ) : (
        <p className="text-xs text-text-muted">Loading...</p>
      )}
    </div>
  )
}

// "UTC" in the database means "never set" (see HouseholdGate), so choosing UTC
// on purpose is stored under its other name.
const EXPLICIT_UTC = 'Etc/UTC'

function timezoneOptions(current: string): string[] {
  let zones: string[] = []
  try {
    zones = (Intl as unknown as { supportedValuesOf?: (key: string) => string[] }).supportedValuesOf?.('timeZone') ?? []
  } catch {
    zones = []
  }
  const set = new Set(zones.filter((z) => z !== 'UTC'))
  set.add(EXPLICIT_UTC)
  const device = deviceTimezone()
  if (device && device !== 'UTC') set.add(device)
  if (current !== 'UTC') set.add(current)
  return [...set].sort()
}

const CURRENCIES = ['EUR', 'USD', 'GBP', 'CHF', 'SEK', 'NOK', 'DKK', 'PLN', 'CZK', 'CAD', 'AUD', 'JPY']

function CurrencySection({ householdId, currency }: { householdId: string; currency: string }) {
  const updateHousehold = useUpdateHousehold(householdId)
  const options = CURRENCIES.includes(currency) ? CURRENCIES : [currency, ...CURRENCIES]
  return (
    <div className="mb-4">
      <label className="block text-sm font-medium text-text mb-1" htmlFor="household-currency">
        Currency for shared expenses
      </label>
      <select
        id="household-currency"
        value={currency}
        disabled={updateHousehold.isPending}
        onChange={(e) => updateHousehold.mutate({ currency: e.target.value })}
        className="w-full h-10 px-3 rounded-xl bg-background border border-text/10 text-sm text-text"
      >
        {options.map((code) => (
          <option key={code} value={code}>{code}</option>
        ))}
      </select>
    </div>
  )
}

function TimezoneSection({ householdId, timezone }: { householdId: string; timezone: string }) {
  const updateHousehold = useUpdateHousehold(householdId)
  const device = deviceTimezone()
  const value = timezone === 'UTC' ? EXPLICIT_UTC : timezone
  const options = useMemo(() => timezoneOptions(timezone), [timezone])

  return (
    <div className="mb-4">
      <label className="block text-sm font-medium text-text mb-1" htmlFor="household-timezone">
        Time zone
      </label>
      <select
        id="household-timezone"
        value={value}
        disabled={updateHousehold.isPending}
        onChange={(e) => updateHousehold.mutate({ timezone: e.target.value })}
        className="w-full h-10 px-3 rounded-xl bg-background border border-text/10 text-sm text-text"
      >
        {options.map((zone) => (
          <option key={zone} value={zone}>
            {zone === EXPLICIT_UTC ? 'UTC' : zone.replace(/_/g, ' ')}
          </option>
        ))}
      </select>
      <p className="text-xs text-text-muted mt-1">
        Reminders and email digests follow this time zone.
        {device && device !== value && device !== 'UTC' && (
          <>
            {' '}
            <button
              type="button"
              className="text-primary font-medium"
              onClick={() => updateHousehold.mutate({ timezone: device })}
            >
              Use this device's ({device.replace(/_/g, ' ')})
            </button>
          </>
        )}
      </p>
    </div>
  )
}

function EditHouseholdNameSection({ householdId, currentName }: { householdId: string; currentName: string }) {
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState(currentName)
  const updateHousehold = useUpdateHousehold(householdId)

  const handleSave = async () => {
    if (!name.trim()) return
    await updateHousehold.mutateAsync({ name: name.trim() })
    setEditing(false)
  }

  if (!editing) {
    return (
      <button
        onClick={() => { setName(currentName); setEditing(true) }}
        className="text-text-muted mb-4 block"
      >
        {currentName}
      </button>
    )
  }

  return (
    <div className="flex gap-2 mb-4">
      <Input
        value={name}
        onChange={(e) => setName(e.target.value)}
        placeholder="Household name"
        className="flex-1 !h-10"
        autoFocus
      />
      <Button size="sm" onClick={handleSave} disabled={!name.trim() || updateHousehold.isPending}>
        {updateHousehold.isPending ? '...' : 'Save'}
      </Button>
      <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
        Cancel
      </Button>
    </div>
  )
}

function EditNameSection({ currentName }: { currentName: string }) {
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState(currentName)
  const updateUser = useUpdateUser()

  const handleSave = async () => {
    if (!name.trim()) return
    await updateUser.mutateAsync({ first_name: name.trim() })
    setEditing(false)
  }

  if (!editing) {
    return (
      <button
        onClick={() => { setName(currentName); setEditing(true) }}
        className="text-sm text-primary font-medium"
      >
        Edit name
      </button>
    )
  }

  return (
    <div className="flex gap-2">
      <Input
        value={name}
        onChange={(e) => setName(e.target.value)}
        placeholder="Your first name"
        className="flex-1 !h-10"
        autoFocus
      />
      <Button size="sm" onClick={handleSave} disabled={!name.trim() || updateUser.isPending}>
        {updateUser.isPending ? '...' : 'Save'}
      </Button>
      <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
        Cancel
      </Button>
    </div>
  )
}

function NotificationsSection({
  dailyEnabled,
  weeklyEnabled,
  remindersTasksEnabled,
  remindersEventsEnabled,
}: {
  dailyEnabled: boolean
  weeklyEnabled: boolean
  remindersTasksEnabled: boolean
  remindersEventsEnabled: boolean
}) {
  const updateUser = useUpdateUser()
  // Until the answer is in, assume everything works (the common case)
  const { data: integrations } = useIntegrations()
  const email = integrations?.email ?? true
  const push = integrations?.push ?? true
  const anyChannel = email || push
  const via = email && push ? 'Email and push' : email ? 'Email' : 'Push notification'
  const needsEmail = 'Needs email, which is not set up on this server'

  return (
    <div className="space-y-3">
      {!anyChannel && (
        <p className="text-sm text-text-muted bg-background rounded-xl p-3">
          This server has neither email nor push notifications set up, so nothing can be sent yet. Add
          the SMTP and VAPID settings to the server's configuration to turn these on.
        </p>
      )}
      {push ? (
        <BrowserNotificationsToggle />
      ) : (
        <ToggleRow
          label="Browser notifications"
          description="Not set up on this server"
          enabled={false}
          onChange={() => {}}
          disabled
        />
      )}
      <div className="border-t border-text/10 pt-3 space-y-3">
      <ToggleRow
        label="Task reminders"
        description={anyChannel ? `${via} on the morning a task is due` : 'Nothing to send them with yet'}
        enabled={anyChannel && remindersTasksEnabled}
        onChange={(v) => updateUser.mutate({ reminders_tasks: v })}
        disabled={updateUser.isPending || !anyChannel}
      />
      <ToggleRow
        label="Event reminders"
        description={anyChannel ? `${via} 1 hour before an event starts` : 'Nothing to send them with yet'}
        enabled={anyChannel && remindersEventsEnabled}
        onChange={(v) => updateUser.mutate({ reminders_events: v })}
        disabled={updateUser.isPending || !anyChannel}
      />
      <ToggleRow
        label="Daily digest"
        description={email ? "Morning email with today's events and reminders" : needsEmail}
        enabled={email && dailyEnabled}
        onChange={(v) => updateUser.mutate({ email_digest_daily: v })}
        disabled={updateUser.isPending || !email}
      />
      <ToggleRow
        label="Weekly digest"
        description={email ? 'Sunday evening summary of the week ahead' : needsEmail}
        enabled={email && weeklyEnabled}
        onChange={(v) => updateUser.mutate({ email_digest_weekly: v })}
        disabled={updateUser.isPending || !email}
      />
      </div>
    </div>
  )
}

function BrowserNotificationsToggle() {
  const [enabled, setEnabled] = useState(false)
  const [loading, setLoading] = useState(true)
  const [showSheet, setShowSheet] = useState(false)
  const [permissionDenied, setPermissionDenied] = useState(false)
  const saveSub = useSavePushSubscription()
  const deleteSub = useDeletePushSubscription()

  useEffect(() => {
    if (!('Notification' in window) || !('serviceWorker' in navigator)) {
      setLoading(false)
      return
    }
    if (Notification.permission === 'denied') {
      setPermissionDenied(true)
      setLoading(false)
      return
    }
    getCurrentPushSubscription()
      .then((sub) => setEnabled(sub !== null))
      .catch((err) => console.warn('Could not read push subscription', err))
      .finally(() => setLoading(false))
  }, [])

  const handleEnable = async () => {
    const sub = await subscribeToPush()
    if (!sub) return
    await saveSub.mutateAsync(sub)
    setEnabled(true)
    setShowSheet(false)
  }

  const handleDisable = async () => {
    const sub = await getCurrentPushSubscription()
    if (sub) {
      await deleteSub.mutateAsync(sub.endpoint)
      await sub.unsubscribe()
    }
    setEnabled(false)
  }

  const handleToggle = () => {
    if (enabled) {
      handleDisable().catch((err) => console.warn('Could not disable push notifications', err))
    } else {
      setShowSheet(true)
    }
  }

  if (!('Notification' in window) || !('serviceWorker' in navigator)) return null
  if (loading) return <div className="h-10 bg-background rounded-xl animate-pulse" />

  return (
    <>
      <ToggleRow
        label="Browser notifications"
        description={
          permissionDenied
            ? 'Blocked in browser settings — allow in site permissions to enable'
            : 'Push alerts for reminders, events, and notices'
        }
        enabled={enabled}
        onChange={handleToggle}
        disabled={permissionDenied || saveSub.isPending || deleteSub.isPending}
      />
      <PushPermissionSheet
        open={showSheet}
        onConfirm={handleEnable}
        onDismiss={() => {
          recordPushDismissal()
          setShowSheet(false)
        }}
      />
    </>
  )
}

function ToggleRow({ label, description, enabled, onChange, disabled }: {
  label: string
  description: string
  enabled: boolean
  onChange: (v: boolean) => void
  disabled?: boolean
}) {
  return (
    <div className="flex items-center justify-between gap-3">
      <div className="min-w-0">
        <p className="text-sm font-medium text-text">{label}</p>
        <p className="text-xs text-text-muted">{description}</p>
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={enabled}
        aria-label={label}
        disabled={disabled}
        onClick={() => onChange(!enabled)}
        className={`
          relative shrink-0 w-11 h-6 rounded-full transition-colors
          ${enabled ? 'bg-primary' : 'bg-text/15'}
          ${disabled ? 'opacity-50' : ''}
        `}
      >
        <span
          className={`
            absolute top-0.5 left-0.5 w-5 h-5 bg-white rounded-full shadow transition-transform
            ${enabled ? 'translate-x-5' : 'translate-x-0'}
          `}
        />
      </button>
    </div>
  )
}

function SekuraSection() {
  const { data: connection, isLoading } = useSekuraConnection()
  const saveMutation = useSaveSekuraKey()
  const deleteMutation = useDeleteSekuraKey()
  const testMutation = useTestSekuraConnection()
  const [apiKey, setApiKey] = useState('')
  const [saveError, setSaveError] = useState('')
  const [testResult, setTestResult] = useState<{ ok: boolean; error?: string } | null>(null)
  const [confirmRemove, setConfirmRemove] = useState(false)

  const handleSave = async () => {
    if (!apiKey.trim()) return
    setSaveError('')
    setTestResult(null)
    try {
      await saveMutation.mutateAsync(apiKey.trim())
      setApiKey('')
    } catch (e: unknown) {
      setSaveError(e instanceof Error ? e.message : 'Failed to save API key')
    }
  }

  const handleTest = async () => {
    setTestResult(null)
    try {
      const result = await testMutation.mutateAsync()
      setTestResult(result)
    } catch (e: unknown) {
      setTestResult({ ok: false, error: e instanceof Error ? e.message : 'Test failed' })
    }
  }

  const handleRemove = async () => {
    setConfirmRemove(false)
    setTestResult(null)
    setSaveError('')
    await deleteMutation.mutateAsync()
  }

  if (isLoading) {
    return <div className="h-10 bg-background rounded-xl animate-pulse" />
  }

  if (connection?.available === false && !connection.configured) {
    return (
      <p className="text-sm text-text-muted">
        Not set up on this server. Add <span className="font-mono text-xs">SEKURA_URL</span> to the server's
        configuration to use Documents.
      </p>
    )
  }

  if (connection?.configured) {
    return (
      <div>
        <div className="flex items-center gap-2 mb-3">
          <span className="w-2.5 h-2.5 rounded-full bg-green-500 shrink-0" />
          <p className="text-sm text-text">
            Connected
            {connection.key_scope && (
              <span className="text-text-muted ml-1">({connection.key_scope} access)</span>
            )}
          </p>
        </div>

        {testResult && (
          <div
            className={`text-xs rounded-xl p-3 mb-3 ${
              testResult.ok
                ? 'bg-green-500/10 text-green-600 dark:text-green-400'
                : 'bg-accent/10 text-accent'
            }`}
          >
            {testResult.ok ? 'Connection successful' : testResult.error}
          </div>
        )}

        <div className="flex gap-2">
          <Button
            size="sm"
            variant="secondary"
            onClick={handleTest}
            disabled={testMutation.isPending}
          >
            {testMutation.isPending ? 'Testing...' : 'Test connection'}
          </Button>

          {confirmRemove ? (
            <>
              <Button size="sm" variant="danger" onClick={handleRemove} disabled={deleteMutation.isPending}>
                {deleteMutation.isPending ? '...' : 'Confirm'}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirmRemove(false)}>
                Cancel
              </Button>
            </>
          ) : (
            <button
              type="button"
              onClick={() => setConfirmRemove(true)}
              className="text-xs text-accent font-medium px-2"
            >
              Remove
            </button>
          )}
        </div>
      </div>
    )
  }

  return (
    <div>
      <p className="text-sm text-text-muted mb-3">
        Connect a Sekura API key to enable hierarchical document storage.
      </p>

      <Input
        type="password"
        value={apiKey}
        onChange={(e) => setApiKey(e.target.value)}
        placeholder="sk_sekura_..."
        className="mb-3 !h-10"
      />

      {saveError && <p className="text-xs text-accent mb-3">{saveError}</p>}

      <Button
        size="sm"
        onClick={handleSave}
        disabled={!apiKey.trim() || saveMutation.isPending}
      >
        {saveMutation.isPending ? 'Connecting...' : 'Connect'}
      </Button>
    </div>
  )
}

function ThemeToggle() {
  const { mode, setMode } = useThemeStore()
  const options: { value: 'system' | 'light' | 'dark'; label: string }[] = [
    { value: 'system', label: 'System' },
    { value: 'light', label: 'Light' },
    { value: 'dark', label: 'Dark' },
  ]

  return (
    <div className="flex gap-2">
      {options.map((opt) => (
        <button
          key={opt.value}
          onClick={() => setMode(opt.value)}
          className={`
            flex-1 py-2 rounded-xl text-sm font-medium transition-all
            ${mode === opt.value
              ? 'bg-primary text-white shadow-md'
              : 'bg-text/5 text-text-muted'
            }
          `}
        >
          {opt.label}
        </button>
      ))}
    </div>
  )
}
