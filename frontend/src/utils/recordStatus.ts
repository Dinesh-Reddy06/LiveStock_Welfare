import type { TFunction } from 'i18next'

import type { EscalationStatus, FacilityType, HistoryEventType, ReferralStatus } from '../types'

// MAJOR PHASE 1 — presentation helpers for the new record/status types,
// following the same "friendly label + badge tone on top of the raw stored
// value" pattern already used by utils/caseStatus.ts and utils/alertMeta.ts.
// Labels are resolved through i18n (see i18n/en.json's referralStatus /
// escalationStatus / facilityType / historyEvent keys) rather than a
// hardcoded English map — every caller must pass the `t` function from its
// own useTranslation().

export function referralStatusLabel(t: TFunction, status: ReferralStatus): string {
  return t(`referralStatus.${status}`)
}

export const REFERRAL_STATUS_TONE: Record<ReferralStatus, 'neutral' | 'primary' | 'accent'> = {
  REQUESTED: 'accent',
  SAMPLE_COLLECTED: 'accent',
  SENT: 'primary',
  RESULT_AVAILABLE: 'primary',
}

// The forward step a vet can move a referral to next, in order — used to
// drive a single "advance" action rather than exposing every status as a
// button (this system never lets a referral move backward).
export const REFERRAL_NEXT_STATUS: Record<ReferralStatus, 'SAMPLE_COLLECTED' | 'SENT' | 'RESULT_AVAILABLE' | null> = {
  REQUESTED: 'SAMPLE_COLLECTED',
  SAMPLE_COLLECTED: 'SENT',
  SENT: 'RESULT_AVAILABLE',
  RESULT_AVAILABLE: null,
}

export function escalationStatusLabel(t: TFunction, status: EscalationStatus): string {
  return t(`escalationStatus.${status}`)
}

export const ESCALATION_STATUS_TONE: Record<EscalationStatus, 'neutral' | 'primary' | 'accent'> = {
  OPEN: 'accent',
  ACKNOWLEDGED: 'primary',
  RESOLVED: 'neutral',
}

export function facilityTypeLabel(t: TFunction, type: FacilityType): string {
  return t(`facilityType.${type}`)
}

// Unified animal/herd health-history timeline (section B) — one badge style
// per underlying record type so a mixed timeline stays scannable.
export function historyEventLabel(t: TFunction, type: HistoryEventType): string {
  return t(`historyEvent.${type}`)
}

export const HISTORY_EVENT_TONE: Record<HistoryEventType, 'neutral' | 'primary' | 'accent'> = {
  HEALTH_REPORT: 'accent',
  VACCINATION: 'primary',
  TREATMENT: 'primary',
  DIAGNOSTIC_REFERRAL: 'neutral',
}
