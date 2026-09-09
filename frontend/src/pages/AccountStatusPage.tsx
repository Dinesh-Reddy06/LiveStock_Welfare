import { Navigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import Alert from '../components/Alert'
import Card from '../components/Card'
import VerificationDocumentUploader from '../components/VerificationDocumentUploader'
import { useAuth } from '../context/AuthContext'
import { postAuthPath } from '../utils/roleHome'

/**
 * PHASE 2 (2026), item 5: the PENDING/REJECTED landing page. Reached
 * directly after a professional signup finishes its document-upload step,
 * and by ProtectedRoute for any later navigation attempt while an account
 * is still PENDING or REJECTED (see ProtectedRoute.tsx) — there is
 * deliberately no dashboard behind either state.
 *
 * The PENDING message is the exact text item 5 specifies, verbatim.
 */
export default function AccountStatusPage() {
  const { t } = useTranslation()
  const { profile, profileLoading, session, signOut } = useAuth()

  if (!session) return <Navigate to="/login" replace />
  if (profileLoading) return <p className="loading-text">{t('common.loading')}</p>
  if (!profile) return <Navigate to="/finish-setup" replace />
  // An APPROVED/ACTIVE account has no business on this page (e.g. a stale
  // bookmark, or an admin approved them in another tab) -- send them on to
  // where they actually belong instead of showing a confusing status page.
  if (profile.verification_status !== 'PENDING' && profile.verification_status !== 'REJECTED') {
    return <Navigate to={postAuthPath(profile)} replace />
  }

  const isRejected = profile.verification_status === 'REJECTED'

  return (
    <div className="page page-narrow account-status-page">
      <Card>
        <h1>{isRejected ? t('auth.accountStatus.rejectedHeading') : t('auth.accountStatus.pendingHeading')}</h1>
        {isRejected ? (
          <>
            <Alert variant="error">{t('auth.accountStatus.rejectedBody')}</Alert>
            {profile.rejection_reason && (
              <p>
                <strong>{t('auth.accountStatus.rejectedReasonLabel')}</strong> {profile.rejection_reason}
              </p>
            )}
          </>
        ) : (
          <Alert variant="info">{t('auth.accountStatus.pendingBody')}</Alert>
        )}

        <h2 className="section-heading" style={{ fontSize: '0.95rem' }}>
          {t('auth.documents.heading')}
        </h2>
        <VerificationDocumentUploader />

        <button type="button" className="button-secondary" onClick={() => void signOut()} style={{ marginTop: '1rem' }}>
          {t('auth.accountStatus.signOut')}
        </button>
      </Card>
    </div>
  )
}
