import { Navigate, Outlet } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { useAuth } from '../context/AuthContext'

export default function ProtectedRoute() {
  const { t } = useTranslation()
  const { session, loading, profile } = useAuth()

  if (loading) return <p>{t('common.loading')}</p>
  if (!session) return <Navigate to="/login" replace />
  // Authenticated but no profile row yet (e.g. signup was interrupted) —
  // send to the retry screen instead of a broken/half-empty dashboard.
  if (!profile) return <Navigate to="/finish-setup" replace />

  return <Outlet />
}
