import type { TFunction } from 'i18next'

import type { CaseUpdateStatus, ReportStatus } from '../types'

// Farmer/vet-friendly presentation on top of the raw health_reports.status
// values — the stored value itself is never renamed (same pattern already
// used for triage_level in UrgencyBadge.tsx). Translated via i18n's
// `status.*` keys (see i18n/en.json) rather than a hardcoded English map, so
// every caller must pass the `t` function from its own useTranslation().
export function statusLabel(t: TFunction, status: ReportStatus): string {
  return t(`status.${status}`)
}

// A case_updates row's own status can also be FIELD_VISIT (a para-vet field
// note — see CaseTimeline.tsx) even though health_reports.status itself
// never is. Superset of statusLabel above, used only where a CaseUpdate's
// status is displayed, never for the report's own status badge.
export function caseUpdateStatusLabel(t: TFunction, status: CaseUpdateStatus): string {
  return t(`status.${status}`)
}

export const STATUS_BADGE_TONE: Record<ReportStatus, 'neutral' | 'primary' | 'accent'> = {
  NEW: 'neutral',
  UNDER_REVIEW: 'accent',
  INVESTIGATING: 'primary',
  RESOLVED: 'primary',
}

// The four steps shown in a simple progress stepper. "NEW" only shows once
// assistance has never been requested — the stepper itself always starts
// from "Requested". Labels come from the `statusSteps.*` i18n keys.
export const STATUS_STEPS: { key: ReportStatus; labelKey: string }[] = [
  { key: 'UNDER_REVIEW', labelKey: 'statusSteps.requested' },
  { key: 'INVESTIGATING', labelKey: 'statusSteps.inProgress' },
  { key: 'RESOLVED', labelKey: 'statusSteps.resolved' },
]

export function statusStepIndex(status: ReportStatus): number {
  return STATUS_STEPS.findIndex((step) => step.key === status)
}
