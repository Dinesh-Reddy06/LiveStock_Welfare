import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import type { AlertListItem } from '../types'
import { ALERT_STATUS_TONE, ALERT_TYPE_ICON, alertStatusLabel, alertTypeLabel, formatDate } from '../utils/alertMeta'
import { Badge } from './Badge'
import Card from './Card'
import Icon from './Icon'
import RiskBadge from './RiskBadge'

interface AlertCardProps {
  alert: AlertListItem
}

/** A single early-warning alert, shown on both the Official dashboard's
 * "recent alerts" section and the full Alerts list — same card, reused. */
export default function AlertCard({ alert }: AlertCardProps) {
  const { t } = useTranslation()
  return (
    <Card>
      <div className="alert-card">
        <div className="alert-card-top">
          <RiskBadge level={alert.risk_level} />
          <Badge tone={ALERT_STATUS_TONE[alert.status]}>{alertStatusLabel(t, alert.status)}</Badge>
        </div>
        <Link to={`/official/alerts/${alert.id}`} className="alert-card-title">
          <Icon name={ALERT_TYPE_ICON[alert.alert_type]} size={16} />
          {alertTypeLabel(t, alert.alert_type)}
        </Link>
        {alert.location && (
          <p className="alert-card-meta">
            <Icon name="mapPin" size={13} />
            {alert.location.village}, {alert.location.district}
          </p>
        )}
        <p className="alert-card-meta">
          <Icon name="activity" size={13} />
          {t('officialAlerts.reportsCount', { count: alert.report_count })}
        </p>
        <p className="alert-card-meta">
          <Icon name="calendar" size={13} />
          {t('officialAlerts.updatedOn', { date: formatDate(alert.updated_at) })}
        </p>
        <p className="alert-card-description">{alert.description}</p>
        <div className="alert-card-actions">
          <Link to={`/official/alerts/${alert.id}`} className="button-secondary">
            {t('common.viewDetails')}
          </Link>
        </div>
      </div>
    </Card>
  )
}
