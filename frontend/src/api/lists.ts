import { useQuery, useMutation, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { apiFetch, hasToken } from './client'
import { currentUserId, defineOffline, newId, patchCached, useOfflineMutation } from '@/offline/define'

export type ListKind = 'groceries' | 'wishlist' | 'packing' | 'other'

export interface ShoppingList {
  id: string
  household_id: string
  name: string
  priority: number
  status: string
  kind: ListKind
  created_by: string
  created_at: string
  updated_at: string
  item_count: number
  checked_count: number
}

export interface ShoppingListCreate {
  id?: string
  name?: string
  priority?: number
  kind?: ListKind
}

export interface ShoppingListUpdate {
  name?: string
  priority?: number
  status?: 'active' | 'archived'
  kind?: ListKind
}

export interface ShoppingItem {
  id: string
  list_id: string
  name: string
  quantity: string
  checked: boolean
  added_by: string | null
  position: number
  recipe_id: string | null
  created_at: string
}

export interface ShoppingItemCreate {
  /** Chosen by the app so an add that is sent twice stays one item. */
  id?: string
  name: string
  quantity?: string
}

export interface ShoppingItemUpdate {
  name?: string
  quantity?: string
  checked?: boolean
}

// --- List hooks ---

export function useShoppingLists(householdId: string, status?: string) {
  const params = status ? `?status=${status}` : ''
  return useQuery({
    queryKey: ['lists', householdId, status],
    queryFn: () => apiFetch<ShoppingList[]>(`/households/${householdId}/lists${params}`),
    enabled: !!householdId && hasToken(),
  })
}

// --- Lists: changes that work offline ---

function listMatches(list: ShoppingList, key: readonly unknown[]): boolean {
  const status = key[2] as string | undefined
  return !status || list.status === status
}

function placeList(qc: QueryClient, householdId: string, list: ShoppingList) {
  patchCached<ShoppingList>(qc, ['lists', householdId], (rows, key) => {
    const at = rows.findIndex((l) => l.id === list.id)
    if (!listMatches(list, key)) return at === -1 ? rows : rows.filter((l) => l.id !== list.id)
    if (at === -1) return [list, ...rows]
    const next = rows.slice()
    next[at] = list
    return next
  })
}

function findList(qc: QueryClient, householdId: string, listId: string): ShoppingList | undefined {
  for (const [, rows] of qc.getQueriesData<ShoppingList[]>({ queryKey: ['lists', householdId] })) {
    const found = Array.isArray(rows) ? rows.find((l) => l.id === listId) : undefined
    if (found) return found
  }
  return undefined
}

function changeList(qc: QueryClient, householdId: string, listId: string, change: (l: ShoppingList) => ShoppingList) {
  const list = findList(qc, householdId, listId)
  if (list) placeList(qc, householdId, change(list))
}

const listKeys = (householdId: string, listId?: string) =>
  listId ? [['lists', householdId], ['list-items', householdId, listId]] : [['lists', householdId]]

const createList = defineOffline<{ householdId: string; list: ShoppingListCreate & { id: string } }, ShoppingList>({
  name: 'list.create',
  request: ({ householdId, list }) => ({ method: 'POST', path: `/households/${householdId}/lists`, body: list }),
  provisional: (qc, { householdId, list }) => {
    const now = new Date().toISOString()
    return {
      household_id: householdId,
      name: '',
      priority: 3,
      status: 'active',
      kind: 'other',
      created_by: currentUserId(qc),
      created_at: now,
      updated_at: now,
      item_count: 0,
      checked_count: 0,
      ...list,
    }
  },
  apply: (qc, v) => {
    placeList(qc, v.householdId, createList.provisional!(qc, v))
    // A new list is empty: no need to wait for the server to say so
    qc.setQueryData<ShoppingItem[]>(['list-items', v.householdId, v.list.id], (old) => old ?? [])
  },
  touches: ({ householdId }) => listKeys(householdId),
})

const updateList = defineOffline<{ householdId: string; listId: string; update: ShoppingListUpdate }, ShoppingList>({
  name: 'list.update',
  request: ({ householdId, listId, update }) => ({
    method: 'PATCH', path: `/households/${householdId}/lists/${listId}`, body: update,
  }),
  apply: (qc, { householdId, listId, update }) =>
    changeList(qc, householdId, listId, (l) => ({ ...l, ...update })),
  touches: ({ householdId }) => listKeys(householdId),
})

const deleteList = defineOffline<{ householdId: string; listId: string }, void>({
  name: 'list.delete',
  request: ({ householdId, listId }) => ({ method: 'DELETE', path: `/households/${householdId}/lists/${listId}` }),
  apply: (qc, { householdId, listId }) =>
    patchCached<ShoppingList>(qc, ['lists', householdId], (rows) => rows.filter((l) => l.id !== listId)),
  touches: ({ householdId }) => listKeys(householdId),
})

const completeList = defineOffline<{ householdId: string; listId: string }, ShoppingList>({
  name: 'list.complete',
  request: ({ householdId, listId }) => ({ method: 'POST', path: `/households/${householdId}/lists/${listId}/complete` }),
  apply: (qc, { householdId, listId }) => {
    changeList(qc, householdId, listId, (l) => ({ ...l, status: 'archived', checked_count: l.item_count }))
    qc.setQueryData<ShoppingItem[]>(['list-items', householdId, listId], (rows) =>
      rows?.map((item) => ({ ...item, checked: true })),
    )
  },
  touches: ({ householdId, listId }) => listKeys(householdId, listId),
})

export function useCreateShoppingList(householdId: string) {
  return useOfflineMutation(createList, (list: ShoppingListCreate) => ({
    householdId,
    list: { ...list, id: list.id ?? newId() },
  }))
}

export function useUpdateShoppingList(householdId: string) {
  return useOfflineMutation(updateList, ({ listId, ...update }: ShoppingListUpdate & { listId: string }) => ({
    householdId, listId, update,
  }))
}

export function useDeleteShoppingList(householdId: string) {
  return useOfflineMutation(deleteList, (listId: string) => ({ householdId, listId }))
}

export function useCompleteShoppingList(householdId: string) {
  return useOfflineMutation(completeList, (listId: string) => ({ householdId, listId }))
}

// --- Item hooks ---

export function useShoppingItems(householdId: string, listId: string) {
  return useQuery({
    queryKey: ['list-items', householdId, listId],
    queryFn: () => apiFetch<ShoppingItem[]>(`/households/${householdId}/lists/${listId}/items`),
    enabled: !!householdId && !!listId && hasToken(),
  })
}

type ItemRef = { householdId: string; listId: string }

function changeItems(qc: QueryClient, { householdId, listId }: ItemRef, change: (rows: ShoppingItem[]) => ShoppingItem[]) {
  const key = ['list-items', householdId, listId]
  const before = qc.getQueryData<ShoppingItem[]>(key)
  if (!before) return
  const after = change(before)
  qc.setQueryData(key, after)
  // Keep the "3 of 7" on the list card in step
  changeList(qc, householdId, listId, (l) => ({
    ...l,
    item_count: after.length,
    checked_count: after.filter((i) => i.checked).length,
  }))
}

const createItem = defineOffline<ItemRef & { item: ShoppingItemCreate & { id: string } }, ShoppingItem>({
  name: 'item.create',
  request: ({ householdId, listId, item }) => ({
    method: 'POST', path: `/households/${householdId}/lists/${listId}/items`, body: item,
  }),
  provisional: (qc, { householdId, listId, item }) => {
    const rows = qc.getQueryData<ShoppingItem[]>(['list-items', householdId, listId]) ?? []
    return {
      list_id: listId,
      quantity: '',
      checked: false,
      added_by: currentUserId(qc) || null,
      position: rows.reduce((max, i) => Math.max(max, i.position), -1) + 1,
      recipe_id: null,
      created_at: new Date().toISOString(),
      ...item,
    }
  },
  apply: (qc, v) => {
    const item = createItem.provisional!(qc, v)
    changeItems(qc, v, (rows) => (rows.some((i) => i.id === item.id) ? rows : [...rows, item]))
  },
  touches: ({ householdId, listId }) => listKeys(householdId, listId),
})

const updateItem = defineOffline<ItemRef & { itemId: string; update: ShoppingItemUpdate }, ShoppingItem>({
  name: 'item.update',
  request: ({ householdId, listId, itemId, update }) => ({
    method: 'PATCH', path: `/households/${householdId}/lists/${listId}/items/${itemId}`, body: update,
  }),
  apply: (qc, v) =>
    changeItems(qc, v, (rows) => rows.map((i) => (i.id === v.itemId ? { ...i, ...v.update } : i))),
  touches: ({ householdId, listId }) => listKeys(householdId, listId),
})

const deleteItem = defineOffline<ItemRef & { itemId: string }, void>({
  name: 'item.delete',
  request: ({ householdId, listId, itemId }) => ({
    method: 'DELETE', path: `/households/${householdId}/lists/${listId}/items/${itemId}`,
  }),
  apply: (qc, v) => changeItems(qc, v, (rows) => rows.filter((i) => i.id !== v.itemId)),
  touches: ({ householdId, listId }) => listKeys(householdId, listId),
})

export function useCreateShoppingItem(householdId: string, listId: string) {
  return useOfflineMutation(createItem, (item: ShoppingItemCreate) => ({
    householdId, listId, item: { ...item, id: item.id ?? newId() },
  }))
}

export function useUpdateShoppingItem(householdId: string, listId: string) {
  return useOfflineMutation(updateItem, ({ itemId, ...update }: ShoppingItemUpdate & { itemId: string }) => ({
    householdId, listId, itemId, update,
  }))
}

export function useDeleteShoppingItem(householdId: string, listId: string) {
  return useOfflineMutation(deleteItem, (itemId: string) => ({ householdId, listId, itemId }))
}

// --- Bulk items, recipes, suggestions ---

export interface RecipeRef {
  url: string
  title: string
}

export interface BulkItemsCreate {
  items: ShoppingItemCreate[]
  recipe?: RecipeRef
}

export interface Recipe {
  id: string
  list_id: string
  url: string
  title: string
  created_by: string
  created_at: string
}

export interface SuggestedItem {
  name: string
  quantity: string
  count: number
}

export interface SuggestionResult {
  enough_history: boolean
  items: SuggestedItem[]
}

export interface ExtractedIngredient {
  name: string
  quantity: string
  staple: boolean
}

export interface RecipeExtract {
  url: string
  title: string
  ingredients: ExtractedIngredient[]
}

export function useAddItemsBulk(householdId: string, listId: string) {
  const qc = useQueryClient()
  return useMutation({
    meta: { silentError: true },
    mutationFn: (body: BulkItemsCreate) =>
      apiFetch<ShoppingItem[]>(`/households/${householdId}/lists/${listId}/items/bulk`, {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['list-items', householdId, listId] })
      qc.invalidateQueries({ queryKey: ['lists', householdId] })
      qc.invalidateQueries({ queryKey: ['recipes', householdId, listId] })
    },
  })
}

export function useRecipes(householdId: string, listId: string) {
  return useQuery({
    queryKey: ['recipes', householdId, listId],
    queryFn: () => apiFetch<Recipe[]>(`/households/${householdId}/lists/${listId}/recipes`),
    enabled: !!householdId && !!listId && hasToken(),
  })
}

export function useDeleteRecipe(householdId: string, listId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ recipeId, removeItems }: { recipeId: string; removeItems: boolean }) =>
      apiFetch<void>(
        `/households/${householdId}/lists/${listId}/recipes/${recipeId}?remove_items=${removeItems}`,
        { method: 'DELETE' },
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['list-items', householdId, listId] })
      qc.invalidateQueries({ queryKey: ['lists', householdId] })
      qc.invalidateQueries({ queryKey: ['recipes', householdId, listId] })
    },
  })
}

export function useSuggestions(householdId: string, listId: string, enabled: boolean) {
  return useQuery({
    queryKey: ['suggestions', householdId, listId],
    queryFn: () =>
      apiFetch<SuggestionResult>(`/households/${householdId}/lists/${listId}/suggestions`),
    enabled: enabled && !!householdId && !!listId && hasToken(),
    staleTime: 0,
  })
}

export function useExtractRecipe(householdId: string, listId: string) {
  return useMutation({
    meta: { silentError: true },
    mutationFn: (url: string) =>
      apiFetch<RecipeExtract>(`/households/${householdId}/lists/${listId}/recipes/extract`, {
        method: 'POST',
        body: JSON.stringify({ url }),
      }),
  })
}
