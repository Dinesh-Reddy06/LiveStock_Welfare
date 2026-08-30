import type { AlertRiskLevel } from '../types'
import Icon, { type IconName } from './Icon'

// A pill matching UrgencyBadge.tsx's visual language, but for the early-
// warning engine's own 3-value risk_level scale (LOW/MEDIUM/HIGH) — a
// deliberately different, coarser measurement than an individual report's
// 4-value triage_level (see types/index.ts's AlertRiskLevel comment). Reuses
// the same LOW/MEDIUM/HIGH color tokens as UrgencyBadge for visual
// consistency, since URGENT simply has no equivalent here.
const COLOR: Record<AlertRiskLevel, string> = {
  LOW: '#2f9e44',
  MEDIUM: '#f08c00',
  HIGH: '#e8590c',
}

const ICON: Record<AlertRiskLevel, IconName> = {
  LOW: 'info',
  MEDIUM: 'alertTriangle',
  HIGH: 'alertTriangle',
}

const LABEL: Record<AlertRiskLevel, string> = {
  LOW: 'Low risk',
  MEDIUM: 'Medium risk',
  HIGH: 'High risk',
}

interface RiskBadgeProps {
  level: AlertRiskLevel
  size?: 'sm' | 'lg'
}

export default function RiskBadge({ level, size = 'sm' }: RiskBadgeProps) {
  return (
    <span className={`urgency-badge urgency-badge-${size}`} style={{ backgroundColor: COLOR[level] }}>
      <Icon name={ICON[level]} size={size === 'lg' ? 18 : 14} />
      {LABEL[level]}
    </span>
  )
}
