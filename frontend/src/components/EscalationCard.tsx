import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import type { CaseEscalationListItem, TriageLevel } from '../types'
import { ESCALATION_STATUS_TONE, escalationStatusLabel } from '../utils/recordStatus'
import { Badge } from './Badge'
import Card from './Card'
import Icon from './Icon'
import UrgencyBadge from './UrgencyBadge'

interface EscalationCardProps {
  escalation: CaseEscalationListItem
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

/** A single escalated case, shown on the official's escalation queue — same
 * card language as AlertCard, but for a single-case signal rather than a
 * population-level alert (MAJOR PHASE 1, section G). */
export default function EscalationCard({ escalation }: EscalationCardProps) {
  const { t } = useTranslation()
  return (
    <Card>
      <div className="alert-card">
        <div className="alert-card-top">
          {escalation.triage_level && <UrgencyBadge level={escalation.triage_level as TriageLevel} />}
          <Badge tone={ESCALATION_STATUS_TONE[escalation.status]}>{escalationStatusLabel(t, escalation.status)}</Badge>
        </div>
        <Link to={`/official/escalations/${escalation.id}`} className="alert-card-title">
          <Icon name="alertTriangle" size={16} />
          {escalation.district}
        </Link>
        {escalation.location && (
          <p className="alert-card-meta">
            <Icon name="mapPin" size={13} />
            {escalation.location.village}, {escalation.location.district}
          </p>
        )}
        {escalation.animal_type && (
          <p className="alert-card-meta">
            <Icon name="activity" size={13} />
            {escalation.animal_type}
          </p>
        )}
        <p className="alert-card-meta">
          <Icon name="calendar" size={13} />
          {t('officialEscalations.escalatedOn', { date: formatDate(escalation.created_at) })}
        </p>
        <p className="alert-card-description">{escalation.reason}</p>
        <div className="alert-card-actions">
          <Link to={`/official/escalations/${escalation.id}`} className="button-secondary">
            {t('common.viewDetails')}
          </Link>
        </div>
      </div>
    </Card>
  )
}
