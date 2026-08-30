import type { ReactNode } from 'react'

import Icon, { type IconName } from './Icon'

type AlertVariant = 'error' | 'info' | 'success'

const ICON_BY_VARIANT: Record<AlertVariant, IconName> = {
  error: 'alertTriangle',
  info: 'info',
  success: 'checkCircle',
}

interface AlertProps {
  variant?: AlertVariant
  children: ReactNode
}

/**
 * Presentational replacement for the old bare `<p role="alert" ...>` error
 * text. Same semantics (role="alert" so screen readers announce it), just
 * styled consistently across every form in the app.
 */
export default function Alert({ variant = 'error', children }: AlertProps) {
  return (
    <div role="alert" className={`alert alert-${variant}`}>
      <Icon name={ICON_BY_VARIANT[variant]} size={18} />
      <span>{children}</span>
    </div>
  )
}
