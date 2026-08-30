import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

import Icon, { type IconName } from './Icon'

interface PageHeaderProps {
  title: string
  description?: string
  actionTo?: string
  actionLabel?: string
  actionIcon?: IconName
  children?: ReactNode
}

/** Shared "title + optional primary action" row used at the top of list
 * and dashboard pages. */
export default function PageHeader({
  title,
  description,
  actionTo,
  actionLabel,
  actionIcon = 'plus',
  children,
}: PageHeaderProps) {
  return (
    <div className="page-header-row">
      <div>
        <h1>{title}</h1>
        {description && <p className="page-header-description">{description}</p>}
      </div>
      <div className="page-header-actions">
        {children}
        {actionTo && actionLabel && (
          <Link to={actionTo} className="button-link">
            <Icon name={actionIcon} size={16} />
            {actionLabel}
          </Link>
        )}
      </div>
    </div>
  )
}
