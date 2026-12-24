import { createFileRoute, Navigate } from '@tanstack/react-router'
import { useMemo, useState } from 'react'
import { useAuth } from 'react-oidc-context'
import { useHouseholds } from '@/api/households'
import { useDeleteMeal, useMeals, useSaveMeal, type Meal, type MealInput, type MealSlot } from '@/api/meals'
import { useShoppingLists } from '@/api/lists'
import { useAiSettings } from '@/api/assistant'
import { BottomSheet, Button, Card, EmptyState, Input } from '@/components/ui'
import { AddRecipeSheet } from '@/components/lists/add-recipe-sheet'
import { addDaysISO, formatDateISO, mondayOf } from '@/utils/dates'

export const Route = createFileRoute('/meals')({ component: MealsPage })

const SLOTS: { value: MealSlot; label: string }[] = [
  { value: 'breakfast', label: 'Breakfast' },
  { value: 'lunch', label: 'Lunch' },
  { value: 'dinner', label: 'Dinner' },
]
const SLOT_ORDER: Record<MealSlot, number> = { breakfast: 0, lunch: 1, dinner: 2 }

function MealsPage() {
  const auth = useAuth()
  const { data: households } = useHouseholds()
  if (!auth.user) return <Navigate to="/login" />
  if (!households?.length) return <Navigate to="/onboarding" />
  return <MealsContent householdId={households[0].id} />
}

type Draft = { id?: string } & MealInput

function MealsContent({ householdId }: { householdId: string }) {
  const [weekStart, setWeekStart] = useState(() => formatDateISO(mondayOf(new Date())))
  const days = useMemo(() => Array.from({ length: 7 }, (_, i) => addDaysISO(weekStart, i)), [weekStart])
  const { data: meals = [], isLoading } = useMeals(householdId, days[0], days[6])
  const saveMeal = useSaveMeal(householdId)
  const deleteMeal = useDeleteMeal(householdId)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [shopFor, setShopFor] = useState<Meal | null>(null)
  const today = formatDateISO(new Date())
  // Reading a recipe needs the household's OpenRouter key; do not offer it otherwise
  const canShop = useAiSettings(householdId).data?.has_key ?? false

  const byDay = useMemo(() => {
    const map = new Map<string, Meal[]>()
    for (const meal of meals) map.set(meal.day, [...(map.get(meal.day) ?? []), meal])
    for (const list of map.values()) list.sort((a, b) => SLOT_ORDER[a.slot] - SLOT_ORDER[b.slot])
    return map
  }, [meals])

  const label = (iso: string, options: Intl.DateTimeFormatOptions) =>
    new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, options)

  return (
    <div className="pb-4">
      <div className="flex items-center justify-between mt-2 mb-4">
        <h1 className="text-2xl font-bold text-text">Meals</h1>
        {weekStart !== formatDateISO(mondayOf(new Date())) && (
          <button
            onClick={() => setWeekStart(formatDateISO(mondayOf(new Date())))}
            className="px-3 py-1.5 rounded-md text-sm font-semibold bg-primary/10 text-primary"
          >
            This week
          </button>
        )}
      </div>

      <div className="flex items-center justify-between mb-4">
        <button aria-label="Previous week" onClick={() => setWeekStart(addDaysISO(weekStart, -7))} className="w-10 h-10 rounded-full bg-tint text-text text-lg">‹</button>
        <p className="font-semibold text-text">
          {label(days[0], { day: 'numeric', month: 'short' })} – {label(days[6], { day: 'numeric', month: 'short' })}
        </p>
        <button aria-label="Next week" onClick={() => setWeekStart(addDaysISO(weekStart, 7))} className="w-10 h-10 rounded-full bg-tint text-text text-lg">›</button>
      </div>

      <div className={`space-y-3 ${isLoading ? 'opacity-60' : ''}`}>
        {days.map((day) => (
          <Card key={day} className={day === today ? 'border-primary' : ''}>
            <div className="flex items-center justify-between mb-1">
              <p className="font-bold text-text">
                {label(day, { weekday: 'long' })}
                <span className="font-normal text-text-muted"> · {label(day, { day: 'numeric', month: 'short' })}</span>
              </p>
              <button
                aria-label={`Plan a meal on ${label(day, { weekday: 'long' })}`}
                onClick={() => setDraft({ day, slot: 'dinner', title: '', recipe_url: null, notes: '' })}
                className="text-sm font-semibold text-primary px-2 py-1"
              >
                + Add
              </button>
            </div>
            {(byDay.get(day) ?? []).length === 0 ? (
              <p className="text-sm text-text-muted">Nothing planned</p>
            ) : (
              <ul className="space-y-2">
                {(byDay.get(day) ?? []).map((meal) => (
                  <li key={meal.id} className="flex items-start gap-3">
                    <button className="flex-1 min-w-0 text-left" onClick={() => setDraft({ ...meal })}>
                      <p className="text-xs uppercase tracking-wide text-text-muted">{meal.slot}</p>
                      <p className="font-medium text-text break-words">{meal.title}</p>
                      {meal.notes && <p className="text-sm text-text-muted break-words">{meal.notes}</p>}
                    </button>
                    {meal.recipe_url && (
                      <div className="flex flex-col items-end gap-1 shrink-0 text-sm">
                        <a href={meal.recipe_url} target="_blank" rel="noopener noreferrer" className="text-primary font-medium">Recipe</a>
                        {canShop && (
                          <button onClick={() => setShopFor(meal)} className="text-primary font-medium">Shop for it</button>
                        )}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        ))}
      </div>

      {!isLoading && meals.length === 0 && (
        <EmptyState title="Nothing on the menu this week" place="market">
          One small job first: pick a day and tap + Add.
        </EmptyState>
      )}

      <MealSheet
        draft={draft}
        onClose={() => setDraft(null)}
        isPending={saveMeal.isPending || deleteMeal.isPending}
        onSave={(meal) => saveMeal.mutate(meal, { onSuccess: () => setDraft(null) })}
        onDelete={(id) => deleteMeal.mutate(id, { onSuccess: () => setDraft(null) })}
      />
      <ShopForMeal householdId={householdId} meal={shopFor} onClose={() => setShopFor(null)} />
    </div>
  )
}

function MealSheet({ draft, onClose, onSave, onDelete, isPending }: {
  draft: Draft | null
  onClose: () => void
  onSave: (meal: Draft) => void
  onDelete: (id: string) => void
  isPending: boolean
}) {
  return (
    <BottomSheet open={!!draft} onClose={onClose}>
      {draft && <MealForm key={draft.id ?? draft.day} draft={draft} onSave={onSave} onDelete={onDelete} isPending={isPending} />}
    </BottomSheet>
  )
}

function MealForm({ draft, onSave, onDelete, isPending }: {
  draft: Draft
  onSave: (meal: Draft) => void
  onDelete: (id: string) => void
  isPending: boolean
}) {
  const [title, setTitle] = useState(draft.title)
  const [slot, setSlot] = useState<MealSlot>(draft.slot)
  const [url, setUrl] = useState(draft.recipe_url ?? '')
  const [notes, setNotes] = useState(draft.notes)
  const link = url.trim()
  const badLink = link !== '' && !/^https?:\/\//i.test(link)

  return (
    <form
      className="flex flex-col gap-4 pb-6"
      onSubmit={(e) => {
        e.preventDefault()
        if (!title.trim() || badLink) return
        onSave({ id: draft.id, day: draft.day, slot, title: title.trim(), recipe_url: link || null, notes: notes.trim() })
      }}
    >
      <h2 className="text-xl font-bold text-text">{draft.id ? 'Edit meal' : 'Plan a meal'}</h2>
      <Input label="What are we eating?" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} autoFocus={!draft.id} placeholder="e.g. Lasagne" />
      <div className="flex gap-2">
        {SLOTS.map((s) => (
          <button
            key={s.value}
            type="button"
            aria-pressed={slot === s.value}
            onClick={() => setSlot(s.value)}
            className={`flex-1 py-2 rounded-xl text-sm font-medium transition-colors ${slot === s.value ? 'bg-primary text-on-primary' : 'bg-surface text-text outline outline-1 -outline-offset-1 outline-edge'}`}
          >
            {s.label}
          </button>
        ))}
      </div>
      <Input
        label="Recipe link (optional)"
        type="url"
        inputMode="url"
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        maxLength={2000}
        placeholder="https://…"
        error={badLink ? 'A link starts with http:// or https://' : undefined}
      />
      <Input label="Notes (optional)" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={1000} />
      <div className="flex gap-3">
        {draft.id && (
          <Button type="button" variant="ghost" disabled={isPending} onClick={() => onDelete(draft.id!)}>Delete</Button>
        )}
        <Button type="submit" className="flex-1" disabled={!title.trim() || badLink || isPending}>Save</Button>
      </div>
    </form>
  )
}

/** Pick a list, then add the recipe's ingredients to it with the normal recipe flow. */
function ShopForMeal({ householdId, meal, onClose }: { householdId: string; meal: Meal | null; onClose: () => void }) {
  const { data: lists = [] } = useShoppingLists(householdId, 'active')
  const [listId, setListId] = useState<string | null>(null)
  const close = () => { setListId(null); onClose() }
  const groceries = lists.filter((l) => l.kind === 'groceries')
  const choices = groceries.length ? groceries : lists

  if (meal && listId) {
    return (
      <AddRecipeSheet
        key={`${meal.id}-${listId}`}
        open
        onClose={close}
        householdId={householdId}
        listId={listId}
        aiEnabled
        initialUrl={meal.recipe_url ?? undefined}
      />
    )
  }
  return (
    <BottomSheet open={!!meal} onClose={close}>
      <div className="pb-6">
        <h2 className="text-xl font-bold text-text mb-1">Shop for {meal?.title}</h2>
        <p className="text-sm text-text-muted mb-4">Choose the list the ingredients go on.</p>
        {choices.length === 0 ? (
          <p className="text-sm text-text-muted">There is no open list yet. Create one under Lists first.</p>
        ) : (
          <div className="space-y-2">
            {choices.map((list) => (
              <button key={list.id} onClick={() => setListId(list.id)} className="w-full text-left px-4 py-3 rounded-xl bg-tint font-medium text-text">
                {list.name}
              </button>
            ))}
          </div>
        )}
      </div>
    </BottomSheet>
  )
}
