import { Link } from 'react-router-dom'

import type { AlertListItem } from '../types'
import { ALERT_STATUS_LABEL, ALERT_STATUS_TONE, ALERT_TYPE_ICON, ALERT_TYPE_LABEL, formatDate } from '../utils/alertMeta'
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
  return (
    <Card>
      <div className="alert-card">
        <div className="alert-card-top">
          <RiskBadge level={alert.risk_level} />
          <Badge tone={ALERT_STATUS_TONE[alert.status]}>{ALERT_STATUS_LABEL[alert.status]}</Badge>
        </div>
        <Link to={`/official/alerts/${alert.id}`} className="alert-card-title">
          <Icon name={ALERT_TYPE_ICON[alert.alert_type]} size={16} />
          {ALERT_TYPE_LABEL[alert.alert_type]}
        </Link>
        {alert.location && (
          <p className="alert-card-meta">
            <Icon name="mapPin" size={13} />
            {alert.location.village}, {alert.location.district}
          </p>
        )}
        <p className="alert-card-meta">
          <Icon name="activity" size={13} />
          {alert.report_count} report{alert.report_count === 1 ? '' : 's'}
        </p>
        <p className="alert-card-meta">
          <Icon name="calendar" size={13} />
          Updated {formatDate(alert.updated_at)}
        </p>
        <p className="alert-card-description">{alert.description}</p>
        <div className="alert-card-actions">
          <Link to={`/official/alerts/${alert.id}`} className="button-secondary">
            View details
          </Link>
        </div>
      </div>
    </Card>
  )
}
