import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import type { AnimalType } from '../types'

interface BadgeProps {
  children: ReactNode
  tone?: 'neutral' | 'primary' | 'accent'
}

export function Badge({ children, tone = 'neutral' }: BadgeProps) {
  return <span className={`badge badge-${tone}`}>{children}</span>
}

// Purely cosmetic grouping of the six existing animal types into a handful
// of badge colors — does not affect any stored value or business rule.
const TYPE_TONE: Record<AnimalType, BadgeProps['tone']> = {
  CATTLE: 'primary',
  BUFFALO: 'primary',
  GOAT: 'accent',
  SHEEP: 'accent',
  POULTRY: 'neutral',
  OTHER: 'neutral',
}

export function AnimalTypeBadge({ type }: { type: AnimalType }) {
  const { t } = useTranslation()
  return <Badge tone={TYPE_TONE[type]}>{t(`animalType.${type}`)}</Badge>
}
