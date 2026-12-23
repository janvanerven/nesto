import { describe, expect, it } from 'vitest'
import { predictCompletion, type Task } from './tasks'

function task(over: Partial<Task>): Task {
  return {
    id: 't1', household_id: 'h1', title: 'T', description: null, status: 'pending', priority: 3,
    assigned_to: null, created_by: 'u1', due_date: null, completed_at: null, category: null,
    recurrence_rule: null, recurrence_interval: 1, recurrence_end: null, last_completed_at: null,
    previous_due_date: null, recurrence_anchor: null, created_at: '', updated_at: '', ...over,
  }
}

// What the app shows when a reminder is ticked offline must match what the
// server will do when the change arrives (task_service.update_task).
describe('predictCompletion', () => {
  const today = new Date(2026, 0, 31)

  it('finishes a one-off reminder', () => {
    const done = predictCompletion(task({ due_date: '2026-01-31' }), today)
    expect(done.status).toBe('done')
    expect(done.completed_at).toBeTruthy()
  })

  it('moves a monthly reminder to the clamped month end, from the anchor', () => {
    const feb = predictCompletion(task({ due_date: '2026-01-31', recurrence_rule: 'monthly', recurrence_anchor: '2026-01-31' }), today)
    expect(feb).toMatchObject({ status: 'pending', due_date: '2026-02-28', previous_due_date: '2026-01-31' })
    const mar = predictCompletion(feb, new Date(2026, 1, 28))
    expect(mar.due_date).toBe('2026-03-31') // not the 28th: computed from the anchor
  })

  it('skips occurrences that were already missed', () => {
    const next = predictCompletion(task({ due_date: '2026-01-05', recurrence_rule: 'weekly', recurrence_anchor: '2026-01-05' }), today)
    expect(next.due_date).toBe('2026-02-02')
  })

  it('finishes the series when the next date is past its end', () => {
    const done = predictCompletion(
      task({ due_date: '2026-01-31', recurrence_rule: 'weekly', recurrence_anchor: '2026-01-31', recurrence_end: '2026-02-03' }),
      today,
    )
    expect(done.status).toBe('done')
  })
})
