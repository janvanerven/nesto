import { useState, type FormEvent, type ReactNode } from 'react'
import { BellRing, CalendarCog, FolderCog, KeyRound, Mail, Sparkles, Ticket, type LucideIcon } from 'lucide-react'
import { Button, Card, Input, Switch } from '@/components/ui'
import { useIntegrations } from '@/api/user'
import { KluzoCard } from '@/components/settings/kluzo-card'
import { restartWithNewSignIn } from '@/auth/config'
import { endSetupSession } from '@/auth/setup-session'
import {
  reloadForNewAddresses,
  useConnectAvizo,
  useDisconnectAvizo,
  useRemoveTokens,
  useSaveAvizoSystems,
  useSaveCalendarHosts,
  useSaveCeleste,
  useSaveDigestHours,
  useSaveEmail,
  useSaveSekuraAddress,
  useSaveSignIn,
  useSaveTokens,
  useRemoveSignIn,
  useServerSettings,
  useTestAvizo,
  type ServerSettings as Settings,
} from '@/api/server-settings'

/**
 * The settings of Nesto as a whole: single sign-on, where Avizo, Céleste,
 * Sekura and Kluzo are, the mail server, the calendar servers at home. Shown to the
 * person who set Nesto up (the owner of its first household) and to whoever has
 * the role Administrator in Kluzo, on Settings, and to a set-up session (`setup`: signed in with the backup code) on /setup.
 * A value the server's environment gives is shown but can't be changed here.
 */
export function ServerSettings({ setup = false }: Readonly<{ setup?: boolean }>) {
  const { data: integrations } = useIntegrations()
  const allowed = setup || !!integrations?.admin
  const setsAccess = setup || !!integrations?.sets_access
  const { data: settings, isError } = useServerSettings(allowed)
  if (!allowed) return null
  if (!settings) {
    return setup ? (
      <p className="text-sm text-text-muted my-6">
        {isError ? 'The settings could not be loaded. Check your connection and open this page again.' : 'Loading…'}
      </p>
    ) : null
  }

  return (
    <section aria-labelledby="server-settings-title" className="mt-8 mb-4">
      <h2 id="server-settings-title" className="text-lg font-bold text-text">Nesto as a whole</h2>
      <p className="text-sm text-text-muted mt-1 mb-4">
        {setup
          ? 'These apply to everyone. Later they are in Settings, for the owner of the first household made in Nesto.'
          : setsAccess
            ? 'These apply to everyone. You see them as the owner of the household that set Nesto up.'
            : 'These apply to everyone. You see them because you are an administrator of Nesto in Kluzo. Single sign-on, access tokens and Kluzo decide who gets in, so only the owner of the household that set Nesto up can change those.'}
      </p>
      {!setup && setsAccess && <SignInCard signIn={settings.sign_in} setup={setup} />}
      <AvizoCard avizo={settings.avizo} setup={setup} />
      <CelesteCard celeste={settings.celeste} />
      {setsAccess && <TokensCard tokens={settings.tokens} />}
      <SekuraCard sekura={settings.sekura} />
      <EmailCard email={settings.email} digests={settings.digests} />
      <CalendarCard calendar={settings.calendar} />
      {/* Not on the set-up page: Kluzo takes over a sign-in there is not yet */}
      {!setup && setsAccess && <KluzoCard />}
      {/* Last on the set-up page: saving it ends the set-up session */}
      {setup && <SignInCard signIn={settings.sign_in} setup={setup} />}
    </section>
  )
}

function withoutTrailingSlashes(address: string): string {
  let end = address.length
  while (end > 0 && address[end - 1] === '/') end--
  return address.slice(0, end)
}

function Title({ icon: Icon, children }: Readonly<{ icon: LucideIcon; children: string }>) {
  return (
    <div className="flex items-center gap-3 mb-3">
      <span className="mark"><Icon size={20} strokeWidth={1.75} aria-hidden="true" /></span>
      <h3 className="text-base font-semibold text-text">{children}</h3>
    </div>
  )
}

function Intro({ children }: Readonly<{ children: ReactNode }>) {
  return <p className="text-sm text-text-muted mb-3">{children}</p>
}

function FromEnvironment() {
  return (
    <p className="text-xs text-text-muted bg-background rounded-lg p-3 mt-3">
      Set in the environment of the server. Remove it there and start Nesto again to change it here.
    </p>
  )
}

function Problem({ text }: Readonly<{ text: string }>) {
  return text ? <p role="alert" className="text-[13px] text-error mt-3">{text}</p> : null
}

function Done({ text, reload }: Readonly<{ text: string; reload?: boolean }>) {
  if (!text) return null
  return (
    <div role="status" className="text-sm text-text bg-tint rounded-lg p-3 mt-3 flex flex-wrap items-center justify-between gap-2">
      <span>{text}</span>
      {reload && (
        <Button size="sm" variant="secondary" onClick={() => void reloadForNewAddresses()}>
          Reload Nesto
        </Button>
      )}
    </div>
  )
}

const message = (e: unknown, fallback: string) => (e instanceof Error && e.message ? e.message : fallback)

// --- Single sign-on -----------------------------------------------------------------

function SignInCard({ signIn, setup }: Readonly<{ signIn: Settings['sign_in']; setup: boolean }>) {
  const save = useSaveSignIn()
  const remove = useRemoveSignIn()
  const isSet = !!signIn.issuer && !!signIn.client_id
  const [publicUrl, setPublicUrl] = useState(signIn.public_url || window.location.origin)
  const [issuer, setIssuer] = useState(signIn.issuer)
  const [clientId, setClientId] = useState(signIn.client_id)
  const [problem, setProblem] = useState('')
  const [done, setDone] = useState('')
  const [confirming, setConfirming] = useState(false)
  const locked = signIn.from_env

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setProblem('')
    setDone('')
    if (!issuer.trim()) return setProblem("Enter the provider's address.")
    if (!clientId.trim()) return setProblem('Enter the client ID the provider gave for Nesto.')
    try {
      await save.mutateAsync({ issuer: issuer.trim(), client_id: clientId.trim(), public_url: publicUrl.trim() })
      // Set-up is over once there is a provider, and a person saving this is
      // signed in with the provider as it was: either way, on to the sign-in page
      if (setup) endSetupSession()
      await restartWithNewSignIn()
    } catch (e) {
      setProblem(message(e, 'Not saved. Try again.'))
    }
  }

  const takeAway = async () => {
    setConfirming(false)
    setProblem('')
    setDone('')
    try {
      await remove.mutateAsync()
      await restartWithNewSignIn()
    } catch (e) {
      setProblem(message(e, 'Not removed. Try again.'))
    }
  }

  return (
    <Card className="mb-4">
      <Title icon={KeyRound}>Single sign-on</Title>
      <Intro>
        People sign in to Nesto through your sign-in provider, such as Authentik. Make a provider there for
        Nesto, of the public kind (no client secret), then enter its address and client ID here. The
        provider must send people back to:
        <span className="block font-mono text-xs break-all mt-1">
          {withoutTrailingSlashes(publicUrl.trim() || window.location.origin)}/callback
        </span>
      </Intro>
      <form onSubmit={submit} className="space-y-3" noValidate>
        <Input label="Nesto's address" type="url" inputMode="url" autoComplete="off" placeholder="https://nesto.example.com"
          value={locked ? signIn.public_url : publicUrl} onChange={(e) => setPublicUrl(e.target.value)}
          disabled={locked} className="disabled:opacity-60" />
        <Input label="Provider's address" type="url" inputMode="url" autoComplete="off"
          placeholder="https://auth.example.com/application/o/nesto/"
          value={locked ? signIn.issuer : issuer} onChange={(e) => setIssuer(e.target.value)}
          disabled={locked} className="disabled:opacity-60" />
        <Input label="Client ID" autoComplete="off" autoCapitalize="none" spellCheck={false}
          value={locked ? signIn.client_id : clientId} onChange={(e) => setClientId(e.target.value)}
          disabled={locked} className="disabled:opacity-60" />
        {!locked && (
          <>
            {isSet && (
              <p className="text-xs text-text-muted">
                Nesto knows people by the ID this provider gives them. With another provider, everyone arrives
                as someone new, without their household.
                {' After saving you sign in again.'}
              </p>
            )}
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" type="submit" disabled={save.isPending}>
                {save.isPending ? 'Checking…' : 'Save'}
              </Button>
              {isSet && (confirming ? (
                <>
                  <Button size="sm" variant="danger" type="button" onClick={takeAway} disabled={remove.isPending}>
                    Remove single sign-on
                  </Button>
                  <Button size="sm" variant="ghost" type="button" onClick={() => setConfirming(false)}>Keep</Button>
                </>
              ) : (
                <button type="button" onClick={() => setConfirming(true)} className="text-xs text-error font-medium px-2">
                  Remove
                </button>
              ))}
            </div>
            {confirming && (
              <p className="text-xs text-text-muted">
                Nobody can sign in until it is set up again. Nesto then prints a backup code in its log, and
                that code opens the set-up page.
              </p>
            )}
          </>
        )}
      </form>
      <Problem text={problem} />
      <Done text={done} />
      {locked && <FromEnvironment />}
      {setup && (
        <p className="text-xs text-text-muted mt-3">
          Saving this ends set-up: the backup code stops working and you sign in as yourself. The first person
          to make a household can change these settings from then on.
        </p>
      )}
    </Card>
  )
}

// --- Avizo --------------------------------------------------------------------

function AvizoCard({ avizo, setup }: Readonly<{ avizo: Settings['avizo']; setup: boolean }>) {
  const connect = useConnectAvizo()
  const disconnect = useDisconnectAvizo()
  const test = useTestAvizo()
  const connected = !!avizo.url && avizo.key_set
  const [editing, setEditing] = useState(false)
  const [url, setUrl] = useState(avizo.url)
  const [key, setKey] = useState('')
  const [problem, setProblem] = useState('')
  const [done, setDone] = useState<{ text: string; reload?: boolean } | null>(null)
  const [confirming, setConfirming] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setProblem('')
    setDone(null)
    if (!url.trim()) return setProblem("Enter Avizo's address.")
    if (!key.trim() && !avizo.key_set) return setProblem('Enter the key Avizo gave for Nesto.')
    try {
      await connect.mutateAsync({ url: url.trim(), key: key.trim() })
      setKey('')
      setEditing(false)
      setDone(setup ? { text: 'Avizo is connected.' } : { text: 'Avizo is connected. Reload Nesto to see its bell on Home.', reload: true })
    } catch (e) {
      setProblem(message(e, 'Avizo was not connected. Try again.'))
    }
  }

  const sendTest = async () => {
    setProblem('')
    setDone(null)
    try {
      await test.mutateAsync()
      setDone({ text: 'A test notification was sent. Look for it in Avizo.' })
    } catch (e) {
      setProblem(message(e, 'The test notification was not sent. Try again.'))
    }
  }

  const remove = async () => {
    setConfirming(false)
    setProblem('')
    try {
      await disconnect.mutateAsync()
      setUrl('')
      setDone({ text: 'Avizo was disconnected.' })
    } catch (e) {
      setProblem(message(e, 'Avizo was not disconnected. Try again.'))
    }
  }

  const body = () => {
    if (connected && !editing) {
      return (
        <>
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-green-500 shrink-0" />
            <p className="text-sm text-text break-all">Connected to {avizo.url}</p>
          </div>
          {!avizo.nesto_url && (
            <p className="text-xs text-text-muted mt-2">
              Nesto doesn't know its own https address, so the buttons under a notification can't open it.
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2 mt-3">
            {!setup && (
              <Button size="sm" variant="secondary" onClick={sendTest} disabled={test.isPending}>
                {test.isPending ? 'Sending…' : 'Send a test'}
              </Button>
            )}
            {!avizo.from_env && (
              <>
                <Button size="sm" variant="ghost" onClick={() => { setEditing(true); setDone(null) }}>
                  Change
                </Button>
                {confirming ? (
                  <>
                    <Button size="sm" variant="danger" onClick={remove} disabled={disconnect.isPending}>
                      Disconnect Avizo
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>Keep</Button>
                  </>
                ) : (
                  <button type="button" onClick={() => setConfirming(true)} className="text-xs text-error font-medium px-2">
                    Disconnect
                  </button>
                )}
              </>
            )}
          </div>
          {confirming && (
            <p className="text-xs text-text-muted mt-2">
              Nesto stops sending to Avizo. What is already there stays, and Nesto's own inbox keeps working.
            </p>
          )}
        </>
      )
    }
    if (avizo.from_env) {
      return <p className="text-sm text-text break-all">{avizo.url || 'No address'}{avizo.key_set ? '' : ' · no key'}</p>
    }
    return (
      <form onSubmit={submit} className="space-y-3" noValidate>
        <Input
          label="Avizo's address"
          type="url"
          inputMode="url"
          autoComplete="off"
          placeholder="https://avizo.example.com"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
        <Input
          label={avizo.key_set ? 'New key' : 'Key'}
          type="password"
          autoComplete="off"
          value={key}
          onChange={(e) => setKey(e.target.value)}
        />
        {avizo.key_set && <p className="text-xs text-text-muted !mt-1.5">Leave empty to keep the saved key.</p>}
        <div className="flex gap-2">
          <Button size="sm" type="submit" disabled={connect.isPending}>
            {connect.isPending ? 'Checking…' : 'Connect Avizo'}
          </Button>
          {editing && (
            <Button size="sm" variant="ghost" type="button" onClick={() => { setEditing(false); setUrl(avizo.url); setKey(''); setProblem('') }}>
              Cancel
            </Button>
          )}
        </div>
      </form>
    )
  }

  return (
    <Card className="mb-4">
      <Title icon={BellRing}>Avizo</Title>
      <Intro>
        Avizo is the notification center your apps share. With it, what Nesto tells someone is also sent to
        them there, and the bell on Home becomes Avizo's. Add Nesto under Systems in Avizo and paste the
        address and the key here.
      </Intro>

      {body()}
      <Problem text={problem} />
      {done && <Done {...done} />}
      {avizo.from_env && <FromEnvironment />}
      {connected && !editing && <AvizoSystems systems={avizo.systems} />}
    </Card>
  )
}

/** Other systems in Avizo that also hear what Nesto tells a person: Céleste, when she keeps watch. */
function AvizoSystems({ systems }: Readonly<{ systems: string[] }>) {
  const save = useSaveAvizoSystems()
  const saved = systems.join(', ')
  const [names, setNames] = useState(saved)
  const [problem, setProblem] = useState('')
  const [done, setDone] = useState('')

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setProblem('')
    setDone('')
    try {
      const next = await save.mutateAsync({ systems: names })
      setNames(next.avizo.systems.join(', '))
      setDone(next.avizo.systems.length ? 'Saved. They hear every notification from now on.' : 'Saved. Only people are told now.')
    } catch (e) {
      setProblem(message(e, 'Not saved. Try again.'))
    }
  }

  return (
    <form onSubmit={submit} noValidate className="border-t border-line mt-4 pt-4">
      <Input
        label="Also send to these systems"
        autoComplete="off"
        autoCapitalize="none"
        placeholder="celeste"
        value={names}
        onChange={(e) => setNames(e.target.value)}
      />
      <p className="text-xs text-text-muted mt-1.5">
        The names Avizo has for them under Systems, with commas between them. Each one hears what Nesto tells
        a person, and what it is about. Leave empty to tell only people.
      </p>
      <Button size="sm" type="submit" className="mt-3" disabled={save.isPending || names.trim() === saved}>
        {save.isPending ? 'Saving…' : 'Save'}
      </Button>
      <Problem text={problem} />
      <Done text={done} />
    </form>
  )
}

// --- Access tokens: how another service asks for a person ----------------------------

function TokensCard({ tokens }: Readonly<{ tokens: Settings['tokens'] }>) {
  const save = useSaveTokens()
  const remove = useRemoveTokens()
  const [issuer, setIssuer] = useState(tokens.issuer)
  const [clientId, setClientId] = useState(tokens.client_id)
  const [readGroups, setReadGroups] = useState(tokens.read_groups.join(', '))
  const [writeGroups, setWriteGroups] = useState(tokens.write_groups.join(', '))
  const [problem, setProblem] = useState('')
  const [done, setDone] = useState('')
  const [confirming, setConfirming] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setProblem('')
    setDone('')
    if (!issuer.trim() || !clientId.trim()) return setProblem('Enter the address and the client ID of the provider for access tokens.')
    if (!readGroups.trim()) return setProblem('Name at least one group that may read.')
    try {
      const next = await save.mutateAsync({
        issuer: issuer.trim(), client_id: clientId.trim(), read_groups: readGroups, write_groups: writeGroups,
      })
      setIssuer(next.tokens.issuer)
      setReadGroups(next.tokens.read_groups.join(', '))
      setWriteGroups(next.tokens.write_groups.join(', '))
      setDone(next.tokens.write_groups.length
        ? 'Saved. A token reads for people in the first group and changes for people in the second.'
        : 'Saved. A token reads for people in the group, and changes nothing.')
    } catch (e) {
      setProblem(message(e, 'Not saved. Try again.'))
    }
  }

  const switchOff = async () => {
    setConfirming(false)
    setProblem('')
    setDone('')
    try {
      await remove.mutateAsync()
      setIssuer('')
      setClientId('')
      setReadGroups('')
      setWriteGroups('')
      setDone('Access tokens are off. No token is accepted.')
    } catch (e) {
      setProblem(message(e, 'Not switched off. Try again.'))
    }
  }

  return (
    <Card className="mb-4">
      <Title icon={Ticket}>Access tokens</Title>
      <Intro>
        How another service, such as Céleste, asks Nesto for a person: with a token your sign-in provider
        gives it for them. Off until you fill this in. Make a second provider for Nesto there, for tokens
        alone, and name it here: never the one people sign in with. A token reads a fixed list of things
        and adds to a shorter one. It never deletes, shares or opens documents or settings.
      </Intro>
      <div className="flex items-center gap-2 mb-3">
        <span className={`w-2.5 h-2.5 rounded-full shrink-0 ${tokens.on ? 'bg-green-500' : 'bg-text/20'}`} />
        <p className="text-sm text-text">{tokens.on ? 'On' : 'Off: no token is accepted'}</p>
      </div>
      <form onSubmit={submit} className="space-y-3" noValidate>
        <Input
          label="Address of the provider for access tokens"
          type="url"
          inputMode="url"
          autoComplete="off"
          placeholder="https://auth.example.com/application/o/nesto-celeste/"
          value={issuer}
          onChange={(e) => setIssuer(e.target.value)}
        />
        <Input
          label="Its client ID"
          autoComplete="off"
          autoCapitalize="none"
          value={clientId}
          onChange={(e) => setClientId(e.target.value)}
        />
        <Input
          label="Groups that may read"
          autoComplete="off"
          autoCapitalize="none"
          placeholder="household"
          value={readGroups}
          onChange={(e) => setReadGroups(e.target.value)}
        />
        <Input
          label="Groups that may also change"
          autoComplete="off"
          autoCapitalize="none"
          placeholder="household"
          value={writeGroups}
          onChange={(e) => setWriteGroups(e.target.value)}
        />
        <p className="text-xs text-text-muted !mt-1.5">
          Group names as your sign-in provider has them, with commas between them. Someone who may change
          must also be in a group that may read. Leave the second empty and a token only reads.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" type="submit" disabled={save.isPending}>
            {save.isPending ? 'Checking…' : 'Save'}
          </Button>
          {tokens.on && (confirming ? (
            <>
              <Button size="sm" variant="danger" type="button" onClick={switchOff} disabled={remove.isPending}>
                Switch access tokens off
              </Button>
              <Button size="sm" variant="ghost" type="button" onClick={() => setConfirming(false)}>Keep</Button>
            </>
          ) : (
            <button type="button" onClick={() => setConfirming(true)} className="text-xs text-error font-medium px-2">
              Switch off
            </button>
          ))}
        </div>
      </form>
      <Problem text={problem} />
      <Done text={done} />
    </Card>
  )
}

// --- Céleste and Sekura: one address each -----------------------------------------

function AddressForm({
  label, placeholder, saved, fromEnv, pending, onSave, savedText, removedText, reload,
}: Readonly<{
  label: string
  placeholder: string
  saved: string
  fromEnv: boolean
  pending: boolean
  onSave: (url: string) => Promise<unknown>
  savedText: string
  removedText: string
  reload?: boolean
}>) {
  const [url, setUrl] = useState(saved)
  const [problem, setProblem] = useState('')
  const [done, setDone] = useState<{ text: string; reload?: boolean } | null>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setProblem('')
    setDone(null)
    try {
      await onSave(url.trim())
      setDone(url.trim() ? { text: savedText, reload } : { text: removedText })
    } catch (e) {
      setProblem(message(e, 'Not saved. Try again.'))
    }
  }

  return (
    <form onSubmit={submit} noValidate>
      <Input
        label={label}
        type="url"
        inputMode="url"
        autoComplete="off"
        placeholder={placeholder}
        value={fromEnv ? saved : url}
        onChange={(e) => setUrl(e.target.value)}
        disabled={fromEnv}
        className="disabled:opacity-60"
      />
      {!fromEnv && (
        <>
          <p className="text-xs text-text-muted mt-1.5">Leave empty to go without.</p>
          <Button size="sm" type="submit" className="mt-3" disabled={pending || url.trim() === saved}>
            {pending ? 'Saving…' : 'Save'}
          </Button>
        </>
      )}
      <Problem text={problem} />
      {done && <Done {...done} />}
      {fromEnv && <FromEnvironment />}
    </form>
  )
}

function CelesteCard({ celeste }: Readonly<{ celeste: Settings['celeste'] }>) {
  const save = useSaveCeleste()
  return (
    <Card className="mb-4">
      <Title icon={Sparkles}>Céleste</Title>
      <Intro>
        Céleste is the household's assistant, a service of her own. With her address here, Home and More open
        her page. She and Nesto must both be on https, on the same site, and she must know Nesto's address.
      </Intro>
      <AddressForm
        label="Céleste's address"
        placeholder="https://celeste.example.com"
        saved={celeste.url}
        fromEnv={celeste.from_env}
        pending={save.isPending}
        onSave={(url) => save.mutateAsync({ url })}
        savedText="Saved. Reload Nesto to see Céleste on Home."
        removedText="Saved. Nesto has no assistant now."
        reload
      />
    </Card>
  )
}

function SekuraCard({ sekura }: Readonly<{ sekura: Settings['sekura'] }>) {
  const save = useSaveSekuraAddress()
  return (
    <Card className="mb-4">
      <Title icon={FolderCog}>Sekura</Title>
      <Intro>
        Documents are kept in Sekura. With its address here, everyone can connect their own Sekura key under
        Document Storage above.
      </Intro>
      <AddressForm
        label="Sekura's address"
        placeholder="https://sekura.example.com"
        saved={sekura.url}
        fromEnv={sekura.from_env}
        pending={save.isPending}
        onSave={(url) => save.mutateAsync({ url })}
        savedText="Saved. Documents can be connected now."
        removedText="Saved. Documents are switched off."
      />
    </Card>
  )
}

// --- Email ----------------------------------------------------------------------

const HOURS = Array.from({ length: 24 }, (_, hour) => hour)
const selectClass =
  'w-full h-[46px] px-3 rounded-[var(--radius-input)] border border-edge bg-surface text-text text-base disabled:opacity-60'

function EmailCard({ email, digests }: Readonly<{ email: Settings['email']; digests: Settings['digests'] }>) {
  const save = useSaveEmail()
  const saveHours = useSaveDigestHours()
  const [host, setHost] = useState(email.host)
  const [port, setPort] = useState(String(email.port))
  const [user, setUser] = useState(email.user)
  const [password, setPassword] = useState('')
  const [removePassword, setRemovePassword] = useState(false)
  const [sender, setSender] = useState(email.sender)
  const [useTls, setUseTls] = useState(email.use_tls)
  const [problem, setProblem] = useState('')
  const [done, setDone] = useState('')
  const [hoursProblem, setHoursProblem] = useState('')

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setProblem('')
    setDone('')
    const number = Number(port)
    if (host.trim() && !(Number.isInteger(number) && number >= 1 && number <= 65535)) {
      return setProblem('Enter a port, such as 587.')
    }
    try {
      await save.mutateAsync({
        host: host.trim(), port: number || 587, user: user.trim(), password,
        remove_password: removePassword, sender: sender.trim(), use_tls: useTls,
      })
      setPassword('')
      setRemovePassword(false)
      setDone(host.trim() ? 'Saved. Reminders and digests are sent through this server.' : 'Saved. Nesto sends no email now.')
    } catch (e) {
      setProblem(message(e, 'Not saved. Try again.'))
    }
  }

  const changeHours = async (next: { daily_hour: number; weekly_hour: number }) => {
    setHoursProblem('')
    try {
      await saveHours.mutateAsync(next)
    } catch (e) {
      setHoursProblem(message(e, 'Not saved. Try again.'))
    }
  }

  const locked = email.from_env
  return (
    <Card className="mb-4">
      <Title icon={Mail}>Email</Title>
      <Intro>The mail server Nesto sends reminders and digests through. Without one, it sends no email.</Intro>
      <form onSubmit={submit} className="space-y-3" noValidate>
        <div className="grid grid-cols-[1fr_6rem] gap-3">
          <Input label="Mail server" autoComplete="off" placeholder="smtp.example.com" value={locked ? email.host : host}
            onChange={(e) => setHost(e.target.value)} disabled={locked} className="min-w-0 disabled:opacity-60" />
          <Input label="Port" inputMode="numeric" autoComplete="off" value={locked ? String(email.port) : port}
            onChange={(e) => setPort(e.target.value)} disabled={locked} className="min-w-0 disabled:opacity-60" />
        </div>
        <Input label="User name" autoComplete="off" value={locked ? email.user : user}
          onChange={(e) => setUser(e.target.value)} disabled={locked} className="disabled:opacity-60" />
        {!locked && (
          <div>
            <Input label={email.password_set ? 'New password' : 'Password'} type="password" autoComplete="new-password"
              value={password} onChange={(e) => { setPassword(e.target.value); setRemovePassword(false) }} />
            {email.password_set && (
              <p className="text-xs text-text-muted mt-1.5">
                {removePassword ? 'The saved password is removed when you save. ' : 'A password is saved. Leave empty to keep it. '}
                <button type="button" className="text-primary font-medium underline" onClick={() => { setRemovePassword(!removePassword); setPassword('') }}>
                  {removePassword ? 'Keep it' : 'Remove it'}
                </button>
              </p>
            )}
          </div>
        )}
        <Input label="Sent from" type="email" autoComplete="off" placeholder="nesto@example.com" value={locked ? email.sender : sender}
          onChange={(e) => setSender(e.target.value)} disabled={locked} className="disabled:opacity-60" />
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-medium text-text">Secure from the first byte</p>
            <p className="text-xs text-text-muted">On for port 465. Off for port 587, where the connection is secured after it opens.</p>
          </div>
          <Switch checked={locked ? email.use_tls : useTls} onChange={setUseTls} label="Secure from the first byte" disabled={locked} />
        </div>
        {!locked && (
          <Button size="sm" type="submit" disabled={save.isPending}>{save.isPending ? 'Saving…' : 'Save'}</Button>
        )}
      </form>
      <Problem text={problem} />
      <Done text={done} />
      {locked && <FromEnvironment />}

      <div className="border-t border-line mt-4 pt-4">
        <p className="text-sm font-bold text-text">When digests go out</p>
        <p className="text-xs text-text-muted mb-3">In the household's own time zone.</p>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-sm text-text">
            <span className="block mb-1.5">Daily, from</span>
            <select className={selectClass} value={digests.daily_hour} disabled={digests.from_env || saveHours.isPending}
              onChange={(e) => void changeHours({ daily_hour: Number(e.target.value), weekly_hour: digests.weekly_hour })}>
              {HOURS.map((hour) => <option key={hour} value={hour}>{String(hour).padStart(2, '0')}:00</option>)}
            </select>
          </label>
          <label className="text-sm text-text">
            <span className="block mb-1.5">Sundays, from</span>
            <select className={selectClass} value={digests.weekly_hour} disabled={digests.from_env || saveHours.isPending}
              onChange={(e) => void changeHours({ daily_hour: digests.daily_hour, weekly_hour: Number(e.target.value) })}>
              {HOURS.map((hour) => <option key={hour} value={hour}>{String(hour).padStart(2, '0')}:00</option>)}
            </select>
          </label>
        </div>
        <Problem text={hoursProblem} />
        {digests.from_env && <FromEnvironment />}
      </div>
    </Card>
  )
}

// --- Calendar servers at home ---------------------------------------------------------

function CalendarCard({ calendar }: Readonly<{ calendar: Settings['calendar'] }>) {
  const save = useSaveCalendarHosts()
  const [hosts, setHosts] = useState(calendar.allowed_hosts)
  const [problem, setProblem] = useState('')
  const [done, setDone] = useState('')

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setProblem('')
    setDone('')
    try {
      const next = await save.mutateAsync({ allowed_hosts: hosts })
      setHosts(next.calendar.allowed_hosts)
      setDone('Saved.')
    } catch (e) {
      setProblem(message(e, 'Not saved. Try again.'))
    }
  }

  return (
    <Card className="mb-4">
      <Title icon={CalendarCog}>Calendar servers at home</Title>
      <Intro>
        Calendar sync only connects to servers on the internet, unless they are named here. Add the calendar
        servers on your home network that people may connect: names or ranges, with commas between them.
      </Intro>
      <form onSubmit={submit} noValidate>
        <Input
          label="Names and ranges"
          autoComplete="off"
          autoCapitalize="none"
          placeholder="nextcloud.lan, 192.168.1.0/24"
          value={calendar.from_env ? calendar.allowed_hosts : hosts}
          onChange={(e) => setHosts(e.target.value)}
          disabled={calendar.from_env}
          className="disabled:opacity-60"
        />
        {!calendar.from_env && (
          <Button size="sm" type="submit" className="mt-3" disabled={save.isPending || hosts.trim() === calendar.allowed_hosts}>
            {save.isPending ? 'Saving…' : 'Save'}
          </Button>
        )}
      </form>
      <Problem text={problem} />
      <Done text={done} />
      {calendar.from_env && <FromEnvironment />}
    </Card>
  )
}
