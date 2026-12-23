import { useState, useEffect } from 'react'
import { Button, Input, BottomSheet, SheetTitle } from '@/components/ui'
import { KindPicker } from './kind-picker'
import type { ListKind, ShoppingList, ShoppingListUpdate } from '@/api/lists'
import { useScrollLock } from '@/utils/use-scroll-lock'

interface EditListSheetProps {
  list: ShoppingList | null
  open: boolean
  onClose: () => void
  onSubmit: (update: ShoppingListUpdate & { listId: string }) => void
  onDelete: (listId: string) => void
  isPending: boolean
}

export function EditListSheet({ list, open, onClose, onSubmit, onDelete, isPending }: EditListSheetProps) {
  const [name, setName] = useState('')
  const [priority, setPriority] = useState(3)
  const [kind, setKind] = useState<ListKind>('other')
  const [confirmDelete, setConfirmDelete] = useState(false)

  useScrollLock(open)

  useEffect(() => {
    if (!list) return
    setName(list.name)
    setPriority(list.priority)
    setKind(list.kind)
    setConfirmDelete(false)
  }, [list])

  if (!list) return null

  function handleSubmit(e: React.FormEvent): void {
    e.preventDefault()
    if (!list) return
    onSubmit({ listId: list.id, name: name.trim(), priority, kind })
  }

  function handleDeleteClick(): void {
    if (!list) return
    if (confirmDelete) {
      onDelete(list.id)
    } else {
      setConfirmDelete(true)
    }
  }

  const priorities = [
    { value: 1, label: 'Urgent', color: 'bg-priority-urgent' },
    { value: 2, label: 'High', color: 'bg-priority-high' },
    { value: 3, label: 'Normal', color: 'bg-priority-normal' },
    { value: 4, label: 'Low', color: 'bg-priority-low' },
  ]

  return (
    <BottomSheet open={open} onClose={onClose}>
      <SheetTitle onClose={onClose}>Edit list</SheetTitle>

      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        <Input
          label="List name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="e.g. Groceries, Birthday wishlist"
        />

        <KindPicker value={kind} onChange={setKind} />

        <div>
          <label className="text-sm font-bold text-text mb-2 block">Priority</label>
          <div className="flex gap-2">
            {priorities.map((p) => (
              <button
                key={p.value}
                type="button"
                onClick={() => setPriority(p.value)}
                className={`
                  flex-1 py-2 rounded-xl text-sm font-medium transition-colors
                  ${priority === p.value
                    ? `${p.color} text-on-primary`
                    : 'bg-surface text-text outline outline-1 -outline-offset-1 outline-edge'
                  }
                `}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex gap-3">
          <Button type="submit" disabled={isPending} className="flex-1">
            {isPending ? 'Saving...' : 'Save changes'}
          </Button>
          <Button
            type="button"
            variant={confirmDelete ? 'danger' : 'ghost'}
            onClick={handleDeleteClick}
            disabled={isPending}
          >
            {confirmDelete ? 'Confirm' : 'Delete'}
          </Button>
        </div>
      </form>
    </BottomSheet>
  )
}
