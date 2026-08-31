import type { IconName } from '../components/Icon'
import type { NotificationType, Role } from '../types'

// Req #14 — presentation helpers for the notification inbox, following the
// same "friendly label/icon on top of the raw stored value" pattern as
// alertMeta.ts / recordStatus.ts.

export const NOTIFICATION_TYPE_ICON: Record<NotificationType, IconName> = {
  CASE_UPDATE: 'stethoscope',
  ALERT: 'alertTriangle',
  TRIAGE_RESULT: 'activity',
  VACCINATION_REMINDER: 'syringe',
  GENERAL: 'info',
}

/** A `related_report_id` points at a different route depending on the
 * viewer's role — a farmer sees their own report, a vet sees it as a case,
 * a para-vet sees it as a field case. Officials never have a direct report
 * route (see App.tsx) — an escalation notification for an official links
 * to the escalation itself instead, via related_alert_id-style handling in
 * the caller. Returns null when this role has nowhere to send a report
 * link (so the caller can render the notification as non-clickable). */
export function reportLinkForRole(role: Role | undefined, reportId: string): string | null {
  switch (role) {
    case 'FARMER':
      return `/reports/${reportId}`
    case 'VETERINARIAN':
      return `/vet/cases/${reportId}`
    case 'PARA_VET':
      return `/para-vet/cases/${reportId}`
    default:
      return null
  }
}

export function alertLinkForRole(role: Role | undefined, alertId: string): string | null {
  return role === 'OFFICIAL' ? `/official/alerts/${alertId}` : null
}

/** Compact "3h ago" / "2d ago" style relative time for the notification
 * list — falls back to a plain date once it's more than a week old, so an
 * old, already-read notification doesn't show a stale-looking "52w ago". */
export function formatRelativeTime(iso: string): string {
  const then = new Date(iso).getTime()
  const now = Date.now()
  const diffMs = Math.max(0, now - then)
  const minutes = Math.floor(diffMs / 60000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  if (days < 7) return `${days}d ago`
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}
