import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import Card from '../components/Card'
import EnvironmentalContextCard from '../components/EnvironmentalContextCard'
import Icon from '../components/Icon'
import UrgencyBadge from '../components/UrgencyBadge'
import type { HealthReportDetail, HealthReportResponse } from '../types'

const PROMINENT_LEVELS = new Set(['HIGH', 'URGENT'])

// Phase 7: structured next-step guidance for every triage level, especially
// LOW/NORMAL — which must never just say "Normal" and stop there. This is
// presentation content only, layered on top of (never replacing) the
// backend's own `triage.guidance`/`triage.reasons`, which remain the
// authoritative assessment text and explanation. Kept on the frontend so
// the existing Triage Engine's scoring logic never has to change to
// improve how its result is explained to a farmer.
//
// i18n: this content lives in i18n/{en,hi,te}.json under
// `reportResult.guidance.<LEVEL>` (whatItMeans: string, whatToDoNow /
// whatToWatchFor: string[]) — looked up per-render with `t()` +
// `returnObjects: true` for the two array fields, rather than hardcoded
// here.

export default function ReportResult() {
  const { t } = useTranslation()
  const location = useLocation()
  const navigate = useNavigate()
  const state = location.state as
    | { result?: HealthReportResponse; mediaUploadErrors?: string[] }
    | { queued: true; localId: string }
    | null
  const result = state && 'result' in state ? state.result : undefined
  const mediaUploadErrors = state && 'mediaUploadErrors' in state ? state.mediaUploadErrors : undefined
  const queued = state && 'queued' in state ? state.queued : false

  const [requesting, setRequesting] = useState(false)
  const [requestError, setRequestError] = useState<string | null>(null)

  // Offline submission (see ReportHealthIssue.tsx's offline queue): there is
  // no server report, and — critically — no real triage result to show,
  // since triage is the backend's rule engine and is never guessed on the
  // client. This is an honest "saved, not yet submitted" screen, not a
  // shortened version of the real result below.
  if (queued) {
    return (
      <div className="page page-narrow">
        <div className="severity-card severity-low">
          <div className="severity-card-top">
            <span className="severity-card-icon">
              <Icon name="cloud" size={30} />
            </span>
            <div>
              <p className="severity-card-eyebrow">{t('reportResult.pendingSyncEyebrow')}</p>
              <span className="urgency-badge urgency-badge-lg" style={{ backgroundColor: '#5a6a62' }}>
                <Icon name="clock" size={18} />
                {t('reportResult.pendingSyncBadge')}
              </span>
            </div>
          </div>
          <p className="guidance-text">{t('reportResult.pendingSyncMessage')}</p>
        </div>

        <Alert variant="info">
          {t('reportResult.pendingSyncNotePrefix')} <Link to="/reports">{t('reportResult.pendingSyncNoteLink')}</Link>
          {t('reportResult.pendingSyncNoteSuffix')}
        </Alert>

        <div className="form-actions">
          <Link to="/dashboard" className="button-secondary">
            <Icon name="arrowLeft" size={15} />
            {t('reportResult.backToDashboard')}
          </Link>
          <Link to="/reports" className="button-secondary">
            <Icon name="report" size={15} />
            {t('reportResult.viewMyReports')}
          </Link>
          <Link to="/report" className="button-link">
            {t('reportResult.reportAnother')}
          </Link>
        </div>
      </div>
    )
  }

  // Reached directly (e.g. page refresh) without a report to show — send
  // back to the form rather than rendering an empty/broken result page.
  if (!result) return <Navigate to="/report" replace />

  const level = result.triage.triage_level
  const prominent = PROMINENT_LEVELS.has(level)
  const guidanceContent = {
    whatItMeans: t(`reportResult.guidance.${level}.whatItMeans`),
    whatToDoNow: t(`reportResult.guidance.${level}.whatToDoNow`, { returnObjects: true }) as string[],
    whatToWatchFor: t(`reportResult.guidance.${level}.whatToWatchFor`, { returnObjects: true }) as string[],
  }

  async function handleRequestAssistance() {
    setRequestError(null)
    setRequesting(true)
    try {
      await apiClient.post<HealthReportDetail>(`/health-reports/${result!.id}/request-assistance`, {})
      navigate(`/reports/${result!.id}`)
    } catch (err) {
      const message =
        err instanceof ApiError ? String(err.detail ?? err.message) : t('reportResult.requestAssistanceFailed')
      setRequestError(message)
    } finally {
      setRequesting(false)
    }
  }

  return (
    <div className="page page-narrow">
      <div className={`severity-card severity-${level.toLowerCase()}`}>
        <div className="severity-card-top">
          <span className="severity-card-icon">
            <Icon name={level === 'LOW' ? 'checkCircle' : 'alertTriangle'} size={30} />
          </span>
          <div>
            <p className="severity-card-eyebrow">{t('reportResult.submitted')}</p>
            <UrgencyBadge level={level} size="lg" />
          </div>
        </div>
        <p className="guidance-text">{result.triage.guidance}</p>
      </div>

      {mediaUploadErrors && mediaUploadErrors.length > 0 && (
        <Alert variant="error">
          {t('reportResult.mediaUploadErrorPrefix', { count: mediaUploadErrors.length, files: mediaUploadErrors.join(', ') })}{' '}
          <Link to={`/reports/${result.id}`}>{t('reportResult.mediaUploadErrorLinkText')}</Link>.
        </Alert>
      )}

      <Card>
        <h2 className="section-heading">
          <Icon name="info" size={17} />
          {t('reportResult.whatThisMeansHeading')}
        </h2>
        <p className="section-hint" style={{ marginTop: 0 }}>
          {guidanceContent.whatItMeans}
        </p>

        <h3 className="guidance-subheading">{t('reportResult.whatToDoNowHeading')}</h3>
        <ul className="guidance-bullet-list">
          {guidanceContent.whatToDoNow.map((item) => (
            <li key={item}>
              <Icon name="checkCircle" size={14} />
              {item}
            </li>
          ))}
        </ul>

        <h3 className="guidance-subheading">{t('reportResult.whatToWatchForHeading')}</h3>
        <ul className="guidance-bullet-list">
          {guidanceContent.whatToWatchFor.map((item) => (
            <li key={item}>
              <Icon name="alertTriangle" size={14} />
              {item}
            </li>
          ))}
        </ul>
      </Card>

      <Card>
        <h2 className="section-heading">
          <Icon name="chevronRight" size={17} />
          {t('reportResult.whyThisLevelHeading')}
        </h2>
        <ul className="reasons-list">
          {result.triage.reasons.map((reason) => (
            <li key={reason}>
              <Icon name="chevronRight" size={14} />
              {reason}
            </li>
          ))}
        </ul>
      </Card>

      <EnvironmentalContextCard endpoint={`/health-reports/${result.id}/weather`} />

      {/* Veterinary assistance is available regardless of triage level — it
          is only made visually more prominent for HIGH/URGENT results, per
          the "recommended but not restricted" requirement. */}
      <Card className={prominent ? 'vet-cta-card vet-cta-card-prominent' : 'vet-cta-card'}>
        <div className="vet-cta-icon">
          <Icon name="stethoscope" size={22} />
        </div>
        <div className="vet-cta-body">
          <h2>{prominent ? t('reportResult.vetRecommendedTitle') : t('reportResult.vetOptionalTitle')}</h2>
          <p>{prominent ? t('reportResult.vetRecommendedBody') : t('reportResult.vetOptionalBody')}</p>
        </div>
        <button type="button" onClick={() => void handleRequestAssistance()} disabled={requesting}>
          <Icon name="stethoscope" size={16} />
          {requesting ? t('common.requesting') : t('reportResult.requestVetAssistance')}
        </button>
      </Card>
      {requestError && <Alert variant="error">{requestError}</Alert>}

      <p className="disclaimer-text">{t('reportResult.disclaimer')}</p>

      <div className="form-actions">
        <Link to="/dashboard" className="button-secondary">
          <Icon name="arrowLeft" size={15} />
          {t('reportResult.backToDashboard')}
        </Link>
        <Link to={`/reports/${result.id}`} className="button-secondary">
          <Icon name="report" size={15} />
          {t('reportResult.viewAndManageReport')}
        </Link>
        <Link to="/report" className="button-link">
          {t('reportResult.reportAnother')}
        </Link>
      </div>
    </div>
  )
}
