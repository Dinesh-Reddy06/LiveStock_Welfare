import type { ReactNode } from 'react'

import Icon from './Icon'

interface AuthShellProps {
  title: string
  subtitle?: string
  children: ReactNode
}

/** Shared branded card wrapper for the login / signup / finish-setup
 * screens. Presentational only — each page keeps its own form state,
 * submit handler and auth calls untouched. */
export default function AuthShell({ title, subtitle, children }: AuthShellProps) {
  return (
    <div className="auth-page">
      <div className="auth-brand">
        <span className="auth-brand-mark">
          <Icon name="shield" size={26} />
        </span>
        <p className="auth-brand-title">Livestock Health Surveillance</p>
        <p className="auth-brand-tagline">Early warning &amp; decision support for farmers</p>
      </div>
      <div className="auth-card">
        <h1>{title}</h1>
        {subtitle && <p className="auth-card-subtitle">{subtitle}</p>}
        {children}
      </div>
    </div>
  )
}
