import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import Icon from './Icon'

interface AuthShellProps {
  title: string
  subtitle?: string
  children: ReactNode
  className?: string
}

/** Shared branded card wrapper for the login / signup / finish-setup
 * screens. Presentational only — each page keeps its own form state,
 * submit handler and auth calls untouched. */
export default function AuthShell({ title, subtitle, children, className }: AuthShellProps) {
  const { t } = useTranslation()

  return (
    <div className={`auth-page${className ? ` ${className}` : ''}`}>
      <div className="auth-brand-panel">
        <div className="auth-brand">
          <span className="auth-brand-mark">
            <Icon name="shield" size={26} />
          </span>
          <p className="auth-brand-title">{t('app.title')}</p>
          <p className="auth-brand-tagline">{t('auth.brandTagline')}</p>
        </div>
        <div className="auth-brand-note">
          <span className="auth-brand-note-icon"><Icon name="activity" size={17} /></span>
          <span>{t('auth.brandNote')}</span>
        </div>
      </div>
      <div className="auth-card auth-card-premium">
        <h1>{title}</h1>
        {subtitle && <p className="auth-card-subtitle">{subtitle}</p>}
        {children}
      </div>
    </div>
  )
}
