import { createFileRoute, Navigate } from '@tanstack/react-router'
import { useMemo, useState } from 'react'
import { useAuth } from 'react-oidc-context'
import { useHouseholdMembers, useHouseholds, type HouseholdMember } from '@/api/households'
import {
  downloadExpensesCsv, useDeleteExpense, useExpenses, useSaveExpense,
  type Expense, type ExpenseInput,
} from '@/api/expenses'
import { Avatar, BottomSheet, Button, Card, Fab, Input, MascotSays } from '@/components/ui'
import { useToastStore } from '@/stores/toast-store'
import { formatDateISO } from '@/utils/dates'
import { formatMoney, parseAmount } from '@/utils/money'

export const Route = createFileRoute('/expenses')({ component: ExpensesPage })

function ExpensesPage() {
  const auth = useAuth()
  const { data: households } = useHouseholds()
  if (!auth.user) return <Navigate to="/login" />
  if (!households?.length) return <Navigate to="/onboarding" />
  return <ExpensesContent householdId={households[0].id} me={auth.user.profile.sub} />
}

type Editing = { expense?: Expense; kind: 'expense' | 'settlement'; preset?: Partial<ExpenseInput> }

function ExpensesContent({ householdId, me }: { householdId: string; me: string }) {
  const { data, isLoading } = useExpenses(householdId)
  const { data: members = [] } = useHouseholdMembers(householdId)
  const saveExpense = useSaveExpense(householdId)
  const deleteExpense = useDeleteExpense(householdId)
  const [editing, setEditing] = useState<Editing | null>(null)
  const showToast = useToastStore((s) => s.show)

  const currency = data?.currency ?? 'EUR'
  const money = (cents: number) => formatMoney(cents, currency)
  const nameOf = (id: string) => {
    if (id === me) return 'You'
    const m = members.find((x) => x.id === id)
    return m ? m.first_name || m.display_name.split(' ')[0] : 'Former member'
  }
  const mine = data?.balances.find((b) => b.user_id === me)?.balance_cents ?? 0
  const allSquare = !!data && data.settle.length === 0

  if (isLoading || !data) {
    return <div className="pb-4"><h1 className="text-2xl font-bold text-text mt-2 mb-4">Expenses</h1><p className="text-text-muted">Loading…</p></div>
  }

  return (
    <div className="pb-24">
      <div className="flex items-center justify-between mt-2 mb-4">
        <h1 className="text-2xl font-bold text-text">Expenses</h1>
        {data.expenses.length > 0 && (
          <button
            onClick={() => downloadExpensesCsv(householdId).catch((e: Error) => showToast(e.message, 'error'))}
            className="px-3 py-1.5 rounded-md text-sm font-semibold bg-surface text-text outline outline-1 -outline-offset-1 outline-edge"
          >
            Export
          </button>
        )}
      </div>

      <Card className="mb-4">
        <p className="text-sm text-text-muted">
          {mine > 0 ? 'You are owed' : mine < 0 ? 'You owe' : 'You are all square'}
        </p>
        {mine !== 0 && (
          <p className={`text-3xl font-bold ${mine > 0 ? 'text-primary' : 'text-error'}`}>{money(Math.abs(mine))}</p>
        )}
        {members.length > 1 && (
          <ul className="mt-3 space-y-2">
            {data.balances.filter((b) => b.user_id !== me && (b.balance_cents !== 0 || members.some((m) => m.id === b.user_id))).map((b) => {
              const member = members.find((m) => m.id === b.user_id)
              return (
                <li key={b.user_id} className="flex items-center gap-2 text-sm">
                  <Avatar name={member?.display_name ?? '?'} src={member?.avatar_url} size="sm" />
                  <span className="flex-1 text-text">{nameOf(b.user_id)}</span>
                  <span className={b.balance_cents > 0 ? 'text-primary font-semibold' : b.balance_cents < 0 ? 'text-error font-semibold' : 'text-text-muted'}>
                    {b.balance_cents > 0 ? `is owed ${money(b.balance_cents)}` : b.balance_cents < 0 ? `owes ${money(-b.balance_cents)}` : 'square'}
                  </span>
                </li>
              )
            })}
          </ul>
        )}
      </Card>

      {!allSquare && (
        <div className="mb-5">
          <h2 className="text-lg font-bold text-text mb-2">Settle up</h2>
          <div className="space-y-2">
            {data.settle.map((p) => (
              <Card key={`${p.from_user}-${p.to_user}`} className="flex items-center gap-3">
                <p className="flex-1 text-sm text-text">
                  <span className="font-semibold">{nameOf(p.from_user)}</span> {p.from_user === me ? 'pay' : 'pays'}{' '}
                  <span className="font-semibold">{p.to_user === me ? 'you' : nameOf(p.to_user)}</span>{' '}
                  <span className="font-bold">{money(p.amount_cents)}</span>
                </p>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setEditing({
                    kind: 'settlement',
                    preset: { paid_by: p.from_user, to_user: p.to_user, amount_cents: p.amount_cents },
                  })}
                >
                  Paid
                </Button>
              </Card>
            ))}
          </div>
        </div>
      )}

      <h2 className="text-lg font-bold text-text mb-2">Recent</h2>
      {data.expenses.length === 0 ? (
        <Card>
          <MascotSays who="ilse" name="Ilse">
            Nothing to count yet. Add what someone paid for and I’ll keep track of who owes whom.
          </MascotSays>
        </Card>
      ) : (
        <div className="space-y-2">
          {data.expenses.map((e) => {
            const myShare = e.shares.find((s) => s.user_id === me)?.share_cents ?? 0
            return (
              <Card key={e.id} interactive onClick={() => setEditing({ expense: e, kind: e.kind })} className="flex items-center gap-3">
                <div className="flex-1 min-w-0">
                  <p className="font-semibold text-text truncate">
                    {e.kind === 'settlement' ? `${nameOf(e.paid_by)} paid ${e.shares[0]?.user_id === me ? 'you' : nameOf(e.shares[0]?.user_id ?? '')} back` : e.description}
                  </p>
                  <p className="text-xs text-text-muted">
                    {new Date(`${e.day}T12:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}
                    {e.kind === 'expense' && ` · ${nameOf(e.paid_by)} paid`}
                    {e.kind === 'expense' && myShare > 0 && ` · your share ${money(myShare)}`}
                  </p>
                </div>
                <p className="font-bold text-text shrink-0">{money(e.amount_cents)}</p>
              </Card>
            )
          })}
        </div>
      )}

      <Fab pulse={data.expenses.length === 0} onClick={() => setEditing({ kind: 'expense' })}>
        +
      </Fab>

      <BottomSheet open={!!editing} onClose={() => setEditing(null)}>
        {editing && (
          <ExpenseForm
            key={editing.expense?.id ?? `${editing.kind}-${editing.preset?.paid_by ?? ''}-${editing.preset?.to_user ?? ''}`}
            editing={editing}
            members={members}
            me={me}
            currency={currency}
            isPending={saveExpense.isPending || deleteExpense.isPending}
            onSave={(input) => saveExpense.mutate(input, { onSuccess: () => setEditing(null) })}
            onDelete={(id) => deleteExpense.mutate(id, { onSuccess: () => setEditing(null) })}
          />
        )}
      </BottomSheet>
    </div>
  )
}

function ExpenseForm({ editing, members, me, currency, isPending, onSave, onDelete }: {
  editing: Editing
  members: HouseholdMember[]
  me: string
  currency: string
  isPending: boolean
  onSave: (input: ExpenseInput & { id?: string }) => void
  onDelete: (id: string) => void
}) {
  const { expense, kind, preset } = editing
  const memberIds = useMemo(() => members.map((m) => m.id), [members])
  const [description, setDescription] = useState(expense?.description ?? '')
  const [amount, setAmount] = useState(() => {
    const cents = expense?.amount_cents ?? preset?.amount_cents
    return cents ? (cents / 100).toFixed(2) : ''
  })
  const [paidBy, setPaidBy] = useState(expense?.paid_by ?? preset?.paid_by ?? me)
  const [toUser, setToUser] = useState(
    (kind === 'settlement' ? expense?.shares[0]?.user_id : undefined) ?? preset?.to_user ?? memberIds.find((id) => id !== me) ?? '',
  )
  const [day, setDay] = useState(expense?.day ?? formatDateISO(new Date()))
  const [between, setBetween] = useState<string[]>(
    expense && kind === 'expense' ? expense.shares.map((s) => s.user_id) : memberIds,
  )
  // Exact amounts per person, as typed; used when the split is not equal
  const wasUnequal = !!expense && kind === 'expense' && new Set(expense.shares.map((s) => s.share_cents)).size > 1
    && Math.max(...expense.shares.map((s) => s.share_cents)) - Math.min(...expense.shares.map((s) => s.share_cents)) > 1
  const [exact, setExact] = useState(wasUnequal)
  const [exactShares, setExactShares] = useState<Record<string, string>>(() =>
    Object.fromEntries((expense?.shares ?? []).map((s) => [s.user_id, (s.share_cents / 100).toFixed(2)])),
  )
  const [confirmDelete, setConfirmDelete] = useState(false)

  const cents = parseAmount(amount)
  const exactCents = between.map((id) => ({ user_id: id, share_cents: parseAmount(exactShares[id] ?? '') ?? 0 }))
  const exactTotal = exactCents.reduce((sum, s) => sum + s.share_cents, 0)
  const exactOff = cents !== null && exact ? cents - exactTotal : 0

  let problem: string | null = null
  if (cents === null) problem = amount.trim() ? 'Enter an amount like 12.50' : ''
  else if (kind === 'settlement' && (!toUser || toUser === paidBy)) problem = 'Choose two different people'
  else if (kind === 'expense' && between.length === 0) problem = 'Choose who it is split between'
  else if (kind === 'expense' && exact && exactOff !== 0) {
    problem = exactOff > 0
      ? `${formatMoney(exactOff, currency)} still to divide`
      : `${formatMoney(-exactOff, currency)} too much divided`
  }
  const canSave = problem === null && (kind === 'settlement' || description.trim() !== '') && !isPending

  const name = (m: HouseholdMember) => (m.id === me ? 'You' : m.first_name || m.display_name.split(' ')[0])
  const people = (selected: (id: string) => boolean, onPick: (id: string) => void, labelText: string) => (
    <div>
      <label className="text-sm font-bold text-text mb-2 block">{labelText}</label>
      <div className="flex gap-3 overflow-x-auto py-1">
        {members.map((m) => (
          <button
            key={m.id}
            type="button"
            aria-pressed={selected(m.id)}
            onClick={() => onPick(m.id)}
            className={`flex flex-col items-center gap-1 min-w-[3.5rem] transition-colors ${selected(m.id) ? 'opacity-100 scale-105' : 'opacity-40'}`}
          >
            <Avatar name={m.display_name} src={m.avatar_url} size="sm" ring={selected(m.id)} />
            <span className="text-xs text-text-muted truncate max-w-[4rem]">{name(m)}</span>
          </button>
        ))}
      </div>
    </div>
  )

  return (
    <form
      className="flex flex-col gap-4 pb-6"
      onSubmit={(e) => {
        e.preventDefault()
        if (!canSave || cents === null) return
        const base = { id: expense?.id, kind, amount_cents: cents, paid_by: paidBy, day }
        if (kind === 'settlement') onSave({ ...base, description: 'Payback', to_user: toUser })
        else if (exact) onSave({ ...base, description: description.trim(), shares: exactCents.filter((s) => s.share_cents > 0) })
        else onSave({ ...base, description: description.trim(), split_between: between })
      }}
    >
      <h2 className="text-xl font-bold text-text">
        {kind === 'settlement' ? (expense ? 'Edit payback' : 'Record a payback') : expense ? 'Edit expense' : 'New expense'}
      </h2>
      {kind === 'expense' && (
        <Input label="What was it for?" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={200} placeholder="e.g. Groceries" autoFocus={!expense} />
      )}
      <Input label={`Amount (${currency})`} value={amount} onChange={(e) => setAmount(e.target.value)} inputMode="decimal" placeholder="0.00" />
      {people((id) => id === paidBy, setPaidBy, kind === 'settlement' ? 'Who paid' : 'Paid by')}
      {kind === 'settlement'
        ? people((id) => id === toUser, setToUser, 'Paid to')
        : (
          <>
            {people(
              (id) => between.includes(id),
              (id) => setBetween(between.includes(id) ? between.filter((x) => x !== id) : [...between, id]),
              'Split between',
            )}
            {between.length > 1 && (
              <label className="flex items-center gap-2 text-sm text-text">
                <input type="checkbox" checked={exact} onChange={(e) => setExact(e.target.checked)} className="w-4 h-4 accent-primary" />
                Not an equal split
              </label>
            )}
            {exact && between.length > 1 && (
              <div className="space-y-2">
                {members.filter((m) => between.includes(m.id)).map((m) => (
                  <div key={m.id} className="flex items-center gap-3">
                    <span className="flex-1 text-sm text-text">{name(m)}</span>
                    <input
                      aria-label={`Share of ${name(m)}`}
                      inputMode="decimal"
                      placeholder="0.00"
                      value={exactShares[m.id] ?? ''}
                      onChange={(e) => setExactShares({ ...exactShares, [m.id]: e.target.value })}
                      className="w-28 h-10 px-3 rounded-xl border border-edge bg-surface text-text text-base text-right"
                    />
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      <Input label="Date" type="date" value={day} onChange={(e) => setDay(e.target.value)} required />
      {problem && <p className="text-sm text-error" role="alert">{problem}</p>}
      <div className="flex gap-3">
        {expense && (
          <Button
            type="button"
            variant={confirmDelete ? 'danger' : 'ghost'}
            disabled={isPending}
            onClick={() => (confirmDelete ? onDelete(expense.id) : setConfirmDelete(true))}
          >
            {confirmDelete ? 'Really delete' : 'Delete'}
          </Button>
        )}
        <Button type="submit" className="flex-1" disabled={!canSave}>Save</Button>
      </div>
    </form>
  )
}
