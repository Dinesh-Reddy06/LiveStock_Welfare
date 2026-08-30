import type { IconName } from '../components/Icon'
import type { AlertStatus, AlertType } from '../types'

// Farmer/official-friendly presentation on top of the raw alerts.alert_type
// / alerts.status values — the stored values are never renamed (same
// pattern as caseStatus.ts's STATUS_LABEL for health_reports.status).
export const ALERT_TYPE_LABEL: Record<AlertType, string> = {
  SYMPTOM_CLUSTER: 'Symptom cluster',
  HIGH_MORTALITY: 'Elevated mortality',
  UNUSUAL_INCREASE: 'Unusual increase in reports',
}

export const ALERT_TYPE_ICON: Record<AlertType, IconName> = {
  SYMPTOM_CLUSTER: 'activity',
  HIGH_MORTALITY: 'alertTriangle',
  UNUSUAL_INCREASE: 'trendingUp',
}

export const ALERT_STATUS_LABEL: Record<AlertStatus, string> = {
  ACTIVE: 'Active',
  INVESTIGATING: 'Investigating',
  RESOLVED: 'Resolved',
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
