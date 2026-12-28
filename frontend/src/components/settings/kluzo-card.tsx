import { useState, type FormEvent } from 'react'
import { ShieldCheck } from 'lucide-react'
import { Button, Card, Input, Switch } from '@/components/ui'
import { useHouseholdMembers, useHouseholds } from '@/api/households'
import {
  useClearKluzoMismatches,
  useConnectKluzo,
  useDisconnectKluzo,
  useKluzo,
  useSaveKluzoMode,
  useTellKluzo,
  type KluzoStatus,
} from '@/api/server-settings'

const APPROVING = 'Approving changes nothing about who can sign in. Kluzo starts deciding who may open Nesto only when you switch that on there.'

const DID: Record<string, string> = {
  read: 'see', write: 'change', delete: 'delete from', manage: 'manage the members of', administer: 'change the settings of',
}

const WHY: Record<string, string> = {
  no_grant: 'nobody there has given this',
  unknown_resource: 'it does not know this household',
  unknown_principal: 'it does not know this person',
  principal_disabled: 'this person is switched off there',
}

const message = (e: unknown, fallback: string) => (e instanceof Error && e.message ? e.message : fallback)
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

/** Connecting Nesto to Kluzo and comparing the two. Kluzo can add administrators; Nesto's own rules decide the rest. */
export function KluzoCard() {
  const { data: status, isError } = useKluzo()
  return (
    <Card className="mb-4">
      <div className="flex items-center gap-3 mb-3">
        <span className="mark"><ShieldCheck size={20} strokeWidth={1.75} aria-hidden="true" /></span>
        <h3 className="text-base font-semibold text-text">Kluzo</h3>
      </div>
      <p className="text-sm text-text-muted mb-3">
        Kluzo keeps track of who may do what across your apps. What people may do in Nesto is still decided by
        Nesto's own rules. Nesto can tell Kluzo which households there are and who is in them, and compare what
        it would answer. While that is on, whoever has the role Administrator for Nesto in Kluzo can change the
        settings of Nesto as a whole too. Only IDs are sent, never names or anything you write.
      </p>
      {status
        ? <Connection status={status} />
        : <p className="text-sm text-text-muted">{isError ? 'This could not be loaded. Open the page again.' : 'Loading…'}</p>}
    </Card>
  )
}

function Connection({ status }: Readonly<{ status: KluzoStatus }>) {
  const connect = useConnectKluzo()
  const disconnect = useDisconnectKluzo()
  const [url, setUrl] = useState(status.url)
  const [problem, setProblem] = useState('')
  const [askingAgain, setAskingAgain] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const { state } = status
  const connected = ['connected', 'manifest_pending', 'app_disabled', 'invalid_client'].includes(state)
  const waiting = state === 'asking' || state === 'requested'

  const ask = async (again: boolean) => {
    setProblem('')
    setAskingAgain(false)
    try {
      await connect.mutateAsync({ url: url.trim(), again })
    } catch (e) {
      setProblem(message(e, 'Not sent. Try again.'))
    }
  }

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!url.trim()) return setProblem("Enter Kluzo's address.")
    if (status.enrolled_before) return setAskingAgain(true)
    void ask(false)
  }

  const remove = async () => {
    setConfirming(false)
    setProblem('')
    try {
      await disconnect.mutateAsync()
      setUrl('')
    } catch (e) {
      setProblem(message(e, 'Not disconnected. Try again.'))
    }
  }

  return (
    <>
      {state === 'requested' && (
        <div role="status" className="bg-tint rounded-lg p-3 mb-3">
          <p className="text-sm text-text">
            Open Kluzo, find Nesto under Requests, check that it shows the same code, then approve it.
          </p>
          <p className="font-mono text-xl font-semibold text-text tracking-wider my-2 break-all">{status.fingerprint}</p>
          <p className="text-xs text-text-muted">{APPROVING}</p>
        </div>
      )}
      {state === 'asking' && (
        <p role="status" className="text-sm text-text mb-3">
          Asking Kluzo at {status.url}.{status.problem && ' It has not answered yet, and Nesto keeps trying.'}
        </p>
      )}
      {state === 'rejected' && <p role="alert" className="text-sm text-error mb-3">{status.problem}</p>}
      {state === 'sign_in_changed' && (
        <p role="alert" className="text-sm text-error mb-3">
          Single sign-on was changed after Nesto was connected. Disconnect, then ask again.
        </p>
      )}

      {connected && (
        <>
          <div className="flex items-center gap-2">
            <span className={`w-2.5 h-2.5 rounded-full shrink-0 ${state === 'connected' || state === 'manifest_pending' ? 'bg-green-500' : 'bg-text/20'}`} />
            <p className="text-sm text-text break-all">Connected to {status.url}</p>
          </div>
          {state === 'app_disabled' && <p role="alert" className="text-sm text-error mt-2">Nesto is switched off in Kluzo. Switch it on there.</p>}
          {state === 'invalid_client' && <p role="alert" className="text-sm text-error mt-2">Kluzo refuses what Nesto identifies itself with. Disconnect, then ask again.</p>}
          {state === 'manifest_pending' && (
            <p className="text-xs text-text-muted mt-2">
              A wider list of what Nesto asks for waits for approval in Kluzo: {status.widened.join(', ')}.
            </p>
          )}
          <Compare status={status} />
        </>
      )}

      {(connected || waiting || state === 'sign_in_changed') ? (
        <div className="flex flex-wrap items-center gap-2 mt-3">
          {confirming ? (
            <>
              <Button size="sm" variant="danger" onClick={remove} disabled={disconnect.isPending}>Disconnect Kluzo</Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>Keep</Button>
            </>
          ) : (
            <button type="button" onClick={() => setConfirming(true)} className="text-xs text-error font-medium min-h-[34px]">
              {waiting ? 'Stop asking' : 'Disconnect'}
            </button>
          )}
          {confirming && (
            <p className="text-xs text-text-muted w-full">
              Nesto forgets the address, its key and the list of differences. What Kluzo holds stays there.
            </p>
          )}
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-3" noValidate>
          <Input label="Kluzo's address" type="url" inputMode="url" autoComplete="off" placeholder="https://kluzo.example.com"
            value={url} onChange={(e) => setUrl(e.target.value)} />
          {!status.can_connect && (
            <p className="text-xs text-text-muted">Set Nesto's own https address under Single sign-on first: Kluzo is told it.</p>
          )}
          <p className="text-xs text-text-muted">{APPROVING}</p>
          {askingAgain ? (
            <>
              <p className="text-sm text-text">Nesto was connected to Kluzo before. Asking again makes a new request there.</p>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" type="button" onClick={() => void ask(true)} disabled={connect.isPending}>Ask again</Button>
                <Button size="sm" variant="ghost" type="button" onClick={() => setAskingAgain(false)}>Cancel</Button>
              </div>
            </>
          ) : (
            <Button size="sm" type="submit" disabled={connect.isPending || !status.can_connect}>
              {connect.isPending ? 'Asking…' : 'Ask to connect'}
            </Button>
          )}
        </form>
      )}
      {problem && <p role="alert" className="text-[13px] text-error mt-3">{problem}</p>}
    </>
  )
}

function Compare({ status }: Readonly<{ status: KluzoStatus }>) {
  const save = useSaveKluzoMode()
  const tell = useTellKluzo()
  const clear = useClearKluzoMismatches()
  const [problem, setProblem] = useState('')
  const on = status.mode === 'shadow'
  const { total, own_total: ownTotal, items } = status.mismatches

  const run = async (action: () => Promise<unknown>, fallback: string) => {
    setProblem('')
    try {
      await action()
    } catch (e) {
      setProblem(message(e, fallback))
    }
  }

  return (
    <div className="border-t border-line mt-3 pt-3">
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-sm font-bold text-text">Compare with Kluzo</p>
          <p className="text-xs text-text-muted">After Nesto allows something, ask Kluzo too and note where it says no.</p>
        </div>
        <Switch label="Compare with Kluzo" checked={on} disabled={save.isPending}
          onChange={(checked) => void run(() => save.mutateAsync({ mode: checked ? 'shadow' : 'off' }), 'Not saved. Try again.')} />
      </div>
      {on && (
        <>
          <p className="text-xs text-text-muted mt-2">
            {status.told_at ? `Kluzo last heard about your households on ${when(status.told_at)}.` : 'Kluzo has not heard about your households yet.'}
            {status.tell_problem && ` The last try failed (${status.tell_problem}); Nesto tries again.`}
          </p>
          <Button size="sm" variant="secondary" className="mt-2" disabled={tell.isPending}
            onClick={() => void run(() => tell.mutateAsync(), 'Kluzo was not told. Try again.')}>
            {tell.isPending ? 'Telling…' : 'Tell Kluzo again'}
          </Button>
        </>
      )}
      <Differences status={status} />
      {total > 0 && (
        <Button size="sm" variant="ghost" className="mt-2" disabled={clear.isPending}
          onClick={() => void run(() => clear.mutateAsync(), 'Not cleared. Try again.')}>
          Clear the list
        </Button>
      )}
      {items.length < ownTotal && <p className="text-xs text-text-muted mt-1">Of yours, the latest {items.length} are shown.</p>}
      {problem && <p role="alert" className="text-[13px] text-error mt-2">{problem}</p>}
    </div>
  )
}

function Differences({ status }: Readonly<{ status: KluzoStatus }>) {
  // Only your own household and Nesto as a whole are listed by person. Someone
  // who has since left your household stays an ID.
  const household = useHouseholds().data?.[0]
  const { data: members } = useHouseholdMembers(household?.id ?? '')
  const person = (id: string) => {
    const found = members?.find((m) => m.id === id)
    return found ? found.first_name || found.display_name : `Person ${id.slice(0, 8)}`
  }
  const thing = (resource: string) =>
    resource.startsWith('nesto:installation/') ? 'Nesto as a whole' : household?.name ?? 'your household'
  const { total, items, others } = status.mismatches
  return (
    <div className="mt-3">
      <p className="text-sm text-text">
        {total === 0 ? 'No differences noted.' : total === 1 ? '1 difference noted.' : `${total} differences noted.`}
        {status.could_not_ask > 0 && ` ${status.could_not_ask} times Kluzo could not be asked.`}
        {status.dropped > 0 && ` ${status.dropped} questions were left out because too many were waiting.`}
      </p>
      {items.length > 0 && (
        <ul className="mt-2 divide-y divide-line">
          {items.map((m) => (
            <li key={`${m.user_id} ${m.permission} ${m.resource} ${m.route} ${m.reason}`} className="py-2">
              <p className="text-sm text-text break-words">
                Nesto let {person(m.user_id)} {DID[m.permission] ?? m.permission} {thing(m.resource)}. Kluzo would not have:{' '}
                {WHY[m.reason] ?? m.reason}.
              </p>
              <p className="text-xs text-text-muted break-all">
                {m.count} {m.count === 1 ? 'time' : 'times'}, last on {when(m.last_at)} · {m.route}
              </p>
            </li>
          ))}
        </ul>
      )}
      {others.length > 0 && (
        <>
          <p className="text-sm font-bold text-text mt-3">In other households</p>
          <p className="text-xs text-text-muted">Only numbers: who it was and which household are not shown.</p>
          <ul className="mt-1 divide-y divide-line">
            {others.map((o) => (
              <li key={`${o.permission} ${o.route}`} className="py-2">
                <p className="text-sm text-text">
                  Nesto let someone {DID[o.permission] ?? o.permission} their household. Kluzo would not have.
                </p>
                <p className="text-xs text-text-muted break-all">
                  {o.count} {o.count === 1 ? 'difference' : 'differences'} · {o.route}
                </p>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}
