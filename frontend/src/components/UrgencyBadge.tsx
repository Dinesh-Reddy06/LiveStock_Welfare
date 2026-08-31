import { useTranslation } from 'react-i18next'

import type { TriageLevel } from '../types'
import Icon, { type IconName } from './Icon'

// Per the approved Phase 0 decision: the database's stored triage_level
// values (LOW / MEDIUM / HIGH / URGENT) are NOT renamed — only the
// frontend's display presents farmer-friendly language on top of them.
// The friendly label is resolved via i18n's `triageFriendly.*` keys so it
// translates with the rest of the UI.
const COLOR: Record<TriageLevel, string> = {
  LOW: '#2f9e44',
  MEDIUM: '#f08c00',
  HIGH: '#e8590c',
  URGENT: '#c92a2a',
}

const ICON: Record<TriageLevel, IconName> = {
  LOW: 'checkCircle',
  MEDIUM: 'info',
  HIGH: 'alertTriangle',
  URGENT: 'alertTriangle',
}

interface UrgencyBadgeProps {
  level: TriageLevel
  size?: 'sm' | 'lg'
}

export default function UrgencyBadge({ level, size = 'sm' }: UrgencyBadgeProps) {
  const { t } = useTranslation()
  return (
    <span className={`urgency-badge urgency-badge-${size}`} style={{ backgroundColor: COLOR[level] }}>
      <Icon name={ICON[level]} size={size === 'lg' ? 18 : 14} />
      {t(`triageFriendly.${level}`)}
    </span>
  )
}

export { COLOR as URGENCY_COLOR }
