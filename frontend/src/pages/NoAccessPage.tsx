import { useTranslation } from 'react-i18next'

import Alert from '../components/Alert'
import Card from '../components/Card'
import { useAuth } from '../context/AuthContext'

/**
 * Defensive fallback: every role in the Requirements Lock (FARMER,
 * VETERINARIAN, PARA_VET, OFFICIAL) has its own dedicated section, so this
 * page is only reached by an account whose role isn't one of those four —
 * e.g. a role added later without a matching UI section yet — instead of an
 * infinite redirect loop between the guarded sections.
 */
export default function NoAccessPage() {
  const { t } = useTranslation()
  const { profile, signOut } = useAuth()

  return (
    <div className="page page-narrow">
      <Card>
        <h1>{t('auth.noAccess.heading')}</h1>
        <Alert variant="info">
          {t('auth.noAccess.body', { role: profile ? ` (${profile.role})` : '' })}
        </Alert>
        <button type="button" className="button-secondary" onClick={() => void signOut()}>
          {t('auth.noAccess.signOut')}
        </button>
      </Card>
    </div>
  )
}
