import { Link } from 'react-router-dom'

import Icon, { type IconName } from './Icon'

interface EmptyStateProps {
  icon: IconName
  title: string
  description?: string
  actionTo?: string
  actionLabel?: string
}

export default function EmptyState({ icon, title, description, actionTo, actionLabel }: EmptyStateProps) {
  return (
    <div className="empty-state">
      <span className="empty-state-icon">
        <Icon name={icon} size={28} />
      </span>
      <p className="empty-state-title">{title}</p>
      {description && <p className="empty-state-description">{description}</p>}
      {actionTo && actionLabel && (
        <Link to={actionTo} className="button-link">
          <Icon name="plus" size={16} />
          {actionLabel}
        </Link>
      )}
    </div>
  )
}
