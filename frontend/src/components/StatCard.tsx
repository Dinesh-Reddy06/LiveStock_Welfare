import { Link } from 'react-router-dom'

import Icon, { type IconName } from './Icon'

interface StatCardProps {
  icon: IconName
  label: string
  value: string | number
  to?: string
  tone?: 'primary' | 'accent'
}

/** Small dashboard metric tile. Purely presentational — the caller supplies
 * already-fetched data, this component fetches nothing itself. */
export default function StatCard({ icon, label, value, to, tone = 'primary' }: StatCardProps) {
  const content = (
    <>
      <span className={`stat-card-icon stat-card-icon-${tone}`}>
        <Icon name={icon} size={22} />
      </span>
      <span className="stat-card-body">
        <span className="stat-card-value">{value}</span>
        <span className="stat-card-label">{label}</span>
      </span>
    </>
  )

  if (to) {
    return (
      <Link to={to} className="stat-card stat-card-link">
        {content}
        <Icon name="chevronRight" size={16} className="stat-card-chevron" />
      </Link>
    )
  }

  return <div className="stat-card">{content}</div>
}
