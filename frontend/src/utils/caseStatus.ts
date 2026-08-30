import type { ReportStatus } from '../types'

// Farmer/vet-friendly presentation on top of the raw health_reports.status
// values — the stored value itself is never renamed (same pattern already
// used for triage_level in UrgencyBadge.tsx).
export const STATUS_LABEL: Record<ReportStatus, string> = {
  NEW: 'Not yet requested',
  UNDER_REVIEW: 'Pending — awaiting a veterinarian',
  INVESTIGATING: 'In progress',
  RESOLVED: 'Resolved',
}

export const STATUS_BADGE_TONE: Record<ReportStatus, 'neutral' | 'primary' | 'accent'> = {
  NEW: 'neutral',
  UNDER_REVIEW: 'accent',
  INVESTIGATING: 'primary',
  RESOLVED: 'primary',
}

// The four steps shown in a simple progress stepper. "NEW" only shows once
// assistance has never been requested — the stepper itself always starts
// from "Requested".
export const STATUS_STEPS: { key: ReportStatus; label: string }[] = [
  { key: 'UNDER_REVIEW', label: 'Requested' },
  { key: 'INVESTIGATING', label: 'In progress' },
  { key: 'RESOLVED', label: 'Resolved' },
]

export function statusStepIndex(status: ReportStatus): number {
  return STATUS_STEPS.findIndex((step) => step.key === status)
}
