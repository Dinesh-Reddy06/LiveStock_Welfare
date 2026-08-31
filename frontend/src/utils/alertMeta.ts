import type { TFunction } from 'i18next'

import type { IconName } from '../components/Icon'
import type { AlertStatus, AlertType } from '../types'

// Farmer/official-friendly presentation on top of the raw alerts.alert_type
// / alerts.status values — the stored values are never renamed (same
// pattern as caseStatus.ts's statusLabel for health_reports.status). Labels
// come from i18n's `alertType.*` / `alertStatus.*` keys — every caller must
// pass the `t` function from its own useTranslation().
export function alertTypeLabel(t: TFunction, type: AlertType): string {
  return t(`alertType.${type}`)
}

export const ALERT_TYPE_ICON: Record<AlertType, IconName> = {
  SYMPTOM_CLUSTER: 'activity',
  HIGH_MORTALITY: 'alertTriangle',
  UNUSUAL_INCREASE: 'trendingUp',
}

export function alertStatusLabel(t: TFunction, status: AlertStatus): string {
  return t(`alertStatus.${status}`)
}

export const ALERT_STATUS_TONE: Record<AlertStatus, 'neutral' | 'primary' | 'accent'> = {
  ACTIVE: 'accent',
  INVESTIGATING: 'primary',
  RESOLVED: 'neutral',
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}
