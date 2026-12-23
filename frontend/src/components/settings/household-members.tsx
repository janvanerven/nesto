import { useState } from 'react'
import { QRCodeSVG } from 'qrcode.react'
import { Avatar, Button } from '@/components/ui'
import {
  inviteLink,
  useCreateInvite,
  useHouseholdMembers,
  useInvites,
  useLeaveHousehold,
  useRemoveMember,
  useRevokeInvite,
  useTransferOwnership,
  type Household,
  type HouseholdMember,
  type Invite,
} from '@/api/households'
import { useToastStore } from '@/stores/toast-store'

/** "ABCDEFGHJK" -> "ABCDE-FGHJK": easier to read aloud. Older UUID codes are left alone. */
function prettyCode(code: string): string {
  return code.length === 10 ? `${code.slice(0, 5)}-${code.slice(5)}` : code
}

function daysLeft(expiresAt: string): string {
  const days = Math.ceil((new Date(expiresAt).getTime() - Date.now()) / 86_400_000)
  if (days <= 0) return 'expires today'
  return days === 1 ? 'expires tomorrow' : `expires in ${days} days`
}

export function MembersSection({ household, currentUserId }: { household: Household; currentUserId?: string }) {
  const { data: members = [] } = useHouseholdMembers(household.id)
  const [openId, setOpenId] = useState<string | null>(null)
  const isOwner = household.role === 'owner'

  if (!members.length) return null

  return (
    <div className="mb-4">
      <p className="text-sm font-medium text-text-muted mb-2">Members</p>
      <div className="space-y-1">
        {members.map((m) => {
          const isMe = m.id === currentUserId
          const canManage = isMe ? members.length > 1 : isOwner
          return (
            <div key={m.id}>
              <button
                type="button"
                disabled={!canManage}
                onClick={() => setOpenId(openId === m.id ? null : m.id)}
                className="w-full flex items-center gap-3 py-1.5 text-left disabled:cursor-default"
                aria-expanded={openId === m.id}
              >
                <Avatar name={m.display_name} src={m.avatar_url} size="sm" />
                <span className="text-sm font-medium text-text flex-1 min-w-0 truncate">
                  {m.first_name || m.display_name}
                  {isMe && <span className="text-text-muted font-normal"> (you)</span>}
                </span>
                {m.role === 'owner' && (
                  <span className="text-xs font-medium text-primary bg-primary/10 rounded-full px-2 py-0.5">Owner</span>
                )}
                {canManage && (
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className={`text-text-muted transition-transform ${openId === m.id ? 'rotate-180' : ''}`} aria-hidden="true">
                    <path d="M6 9l6 6 6-6" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                )}
              </button>
              {openId === m.id && canManage && (
                <MemberActions
                  household={household}
                  member={m}
                  isMe={isMe}
                  isOwner={isOwner}
                  onDone={() => setOpenId(null)}
                />
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}

function MemberActions({
  household, member, isMe, isOwner, onDone,
}: {
  household: Household
  member: HouseholdMember
  isMe: boolean
  isOwner: boolean
  onDone: () => void
}) {
  const remove = useRemoveMember(household.id)
  const leave = useLeaveHousehold(household.id)
  const transfer = useTransferOwnership(household.id)
  const [confirm, setConfirm] = useState<'remove' | 'leave' | 'owner' | null>(null)
  const name = member.first_name || member.display_name
  const busy = remove.isPending || leave.isPending || transfer.isPending

  if (isMe) {
    return (
      <div className="ml-11 mb-2">
        {confirm === 'leave' ? (
          <div className="bg-accent/10 rounded-xl p-3">
            <p className="text-sm text-text mb-1 font-medium">Leave {household.name}?</p>
            <p className="text-xs text-text-muted mb-3">
              You lose access to everything in it. What you added stays for the others.
              {isOwner && ' The longest-standing member becomes the owner.'}
            </p>
            <div className="flex gap-2">
              <Button size="sm" variant="danger" disabled={busy} onClick={() => leave.mutate()}>
                {leave.isPending ? 'Leaving...' : 'Leave household'}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirm(null)}>Cancel</Button>
            </div>
          </div>
        ) : (
          <button type="button" className="text-sm font-medium text-accent" onClick={() => setConfirm('leave')}>
            Leave household
          </button>
        )}
      </div>
    )
  }

  return (
    <div className="ml-11 mb-2">
      {confirm === 'remove' && (
        <div className="bg-accent/10 rounded-xl p-3">
          <p className="text-sm text-text mb-1 font-medium">Remove {name}?</p>
          <p className="text-xs text-text-muted mb-3">
            They lose access right away, including their calendar feed link. What they added stays.
          </p>
          <div className="flex gap-2">
            <Button size="sm" variant="danger" disabled={busy} onClick={() => remove.mutate(member.id, { onSuccess: onDone })}>
              {remove.isPending ? 'Removing...' : 'Remove'}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setConfirm(null)}>Cancel</Button>
          </div>
        </div>
      )}
      {confirm === 'owner' && (
        <div className="bg-background rounded-xl p-3">
          <p className="text-sm text-text mb-1 font-medium">Make {name} the owner?</p>
          <p className="text-xs text-text-muted mb-3">Only the owner can remove members. You stay a member.</p>
          <div className="flex gap-2">
            <Button size="sm" disabled={busy} onClick={() => transfer.mutate(member.id, { onSuccess: onDone })}>
              {transfer.isPending ? 'Saving...' : 'Make owner'}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setConfirm(null)}>Cancel</Button>
          </div>
        </div>
      )}
      {confirm === null && (
        <div className="flex gap-4">
          <button type="button" className="text-sm font-medium text-accent" onClick={() => setConfirm('remove')}>
            Remove
          </button>
          <button type="button" className="text-sm font-medium text-primary" onClick={() => setConfirm('owner')}>
            Make owner
          </button>
        </div>
      )}
    </div>
  )
}

export function InviteSection({ household, currentUserId }: { household: Household; currentUserId?: string }) {
  const { data: invites = [] } = useInvites(household.id)
  const { data: members = [] } = useHouseholdMembers(household.id)
  const createInvite = useCreateInvite(household.id)
  const [shown, setShown] = useState<string | null>(null)
  const open = invites.find((i) => i.code === shown) ?? null

  const nameOf = (id: string | null) => {
    const m = members.find((x) => x.id === id)
    return m ? m.first_name || m.display_name : 'someone'
  }

  return (
    <div>
      {invites.length > 0 && (
        <div className="mb-3">
          <p className="text-sm font-medium text-text-muted mb-2">Open invites</p>
          <div className="space-y-2">
            {invites.map((invite) => (
              <InviteRow
                key={invite.code}
                household={household}
                invite={invite}
                expanded={open?.code === invite.code}
                onToggle={() => setShown(shown === invite.code ? null : invite.code)}
                byline={invite.created_by === currentUserId ? 'by you' : `by ${nameOf(invite.created_by)}`}
                canRevoke={household.role === 'owner' || invite.created_by === currentUserId}
              />
            ))}
          </div>
        </div>
      )}
      <Button
        variant="secondary"
        size="sm"
        disabled={createInvite.isPending}
        onClick={() => createInvite.mutate(undefined, { onSuccess: (invite) => setShown(invite.code) })}
      >
        {createInvite.isPending ? 'Creating...' : 'Invite someone'}
      </Button>
      <p className="text-xs text-text-muted mt-2">Each invite works once and lasts 7 days.</p>
    </div>
  )
}

function InviteRow({
  household, invite, expanded, onToggle, byline, canRevoke,
}: {
  household: Household
  invite: Invite
  expanded: boolean
  onToggle: () => void
  byline: string
  canRevoke: boolean
}) {
  const revoke = useRevokeInvite(household.id)
  const showToast = useToastStore((s) => s.show)
  const link = inviteLink(invite.code)
  const canShare = typeof navigator !== 'undefined' && typeof navigator.share === 'function'

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link)
      showToast('Invite link copied', 'info')
    } catch {
      showToast('Could not copy. Select the code and copy it by hand.')
    }
  }

  const share = async () => {
    try {
      await navigator.share({ title: `Join ${household.name} on Nesto`, url: link })
    } catch {
      // closed the share sheet: nothing to do
    }
  }

  return (
    <div className="bg-background rounded-xl p-3">
      <button type="button" onClick={onToggle} className="w-full flex items-center justify-between gap-3 text-left" aria-expanded={expanded}>
        <span className="font-mono text-sm font-semibold text-primary tracking-wide">{prettyCode(invite.code)}</span>
        <span className="text-xs text-text-muted text-right">{byline}, {daysLeft(invite.expires_at)}</span>
      </button>
      {expanded && (
        <div className="mt-3">
          <div className="flex justify-center bg-white rounded-xl p-3 mb-3">
            <QRCodeSVG value={link} size={168} />
          </div>
          <p className="text-xs text-text-muted text-center mb-3">
            Scan with a phone camera, or share the link. They sign in and land in {household.name}.
          </p>
          <div className="flex flex-wrap gap-2 justify-center">
            {canShare && <Button size="sm" onClick={share}>Share</Button>}
            <Button size="sm" variant={canShare ? 'ghost' : 'primary'} onClick={copy}>Copy link</Button>
            {canRevoke && (
              <Button size="sm" variant="ghost" className="!text-accent" disabled={revoke.isPending} onClick={() => revoke.mutate(invite.code)}>
                {revoke.isPending ? 'Revoking...' : 'Revoke'}
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
