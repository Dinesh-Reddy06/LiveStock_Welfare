import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import Card from '../components/Card'
import CaseTimeline from '../components/CaseTimeline'
import DiagnosticsEscalationCard from '../components/DiagnosticsEscalationCard'
import EnvironmentalContextCard from '../components/EnvironmentalContextCard'
import Icon from '../components/Icon'
import MediaGallery from '../components/MediaGallery'
import MediaUploader from '../components/MediaUploader'
import UrgencyBadge from '../components/UrgencyBadge'
import type { HealthReportDetail, MediaItem } from '../types'
import { STATUS_STEPS, statusStepIndex } from '../utils/caseStatus'

/** Farmer's own view of a single health report: the triage result, the
 * status of any veterinary assistance request, photo/video evidence, and
 * the case activity timeline. (The veterinarian's view of the same report
 * is a separate, dedicated page — see VetCaseDetailPage.tsx.) */
export default function ReportDetailPage() {
  const { t } = useTranslation()
  const { reportId } = useParams<{ reportId: string }>()

  const [detail, setDetail] = useState<HealthReportDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [requesting, setRequesting] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [deletingMediaId, setDeletingMediaId] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!reportId) return
    try {
      const loaded = await apiClient.get<HealthReportDetail>(`/health-reports/${reportId}`)
      setDetail(loaded)
      setError(null)
    } catch {
      setError(t('reportDetail.loadError'))
    } finally {
      setLoading(false)
    }
  }, [reportId, t])

  useEffect(() => {
    void load()
  }, [load])

  async function handleRequestAssistance() {
    if (!reportId) return
    setActionError(null)
    setRequesting(true)
    try {
      const updated = await apiClient.post<HealthReportDetail>(`/health-reports/${reportId}/request-assistance`, {})
      setDetail(updated)
    } catch (err) {
      setActionError(err instanceof ApiError ? String(err.detail ?? err.message) : t('reportDetail.requestFailed'))
    } finally {
      setRequesting(false)
    }
  }

  async function handleUpload(file: File) {
    if (!reportId) return
    const media = await apiClient.uploadFile<MediaItem>(`/health-reports/${reportId}/media`, file)
    setDetail((prev) => (prev ? { ...prev, media: [media, ...prev.media] } : prev))
  }

  async function handleDeleteMedia(mediaId: string) {
    if (!reportId) return
    setDeletingMediaId(mediaId)
    try {
      await apiClient.delete(`/health-reports/${reportId}/media/${mediaId}`)
      setDetail((prev) => (prev ? { ...prev, media: prev.media.filter((m) => m.id !== mediaId) } : prev))
    } catch {
      setActionError(t('reportDetail.removeMediaFailed'))
    } finally {
      setDeletingMediaId(null)
    }
  }

  if (loading) return <p className="loading-text">{t('common.loading')}</p>
  if (error || !detail) return <Alert variant="error">{error ?? t('reportDetail.notFound')}</Alert>

  const stepIndex = statusStepIndex(detail.status)
  const historyName = detail.animal
    ? detail.animal.name_or_tag || t('reportDetail.thisAnimal')
    : detail.herd?.herd_name || t('reportDetail.thisHerd')

  return (
    <div className="page page-narrow">
      <div>
        <Link to="/reports" className="icon-link">
          <Icon name="arrowLeft" size={14} />
          {t('reportDetail.backToMyReports')}
        </Link>
        <h1 style={{ marginTop: '0.6rem' }}>
          {t('reportDetail.reportHeading', { animalType: detail.animal_type, count: detail.affected_count })}
        </h1>
        <p className="page-header-description">
          {t('reportDetail.submittedOn', { date: new Date(detail.created_at).toLocaleDateString() })}
        </p>
      </div>

      <Card>
        <div className="severity-card-top" style={{ marginBottom: '0.5rem' }}>
          <UrgencyBadge level={detail.triage.triage_level} size="lg" />
        </div>
        <p className="guidance-text">{t(`triageGuidance.${detail.triage.triage_level}`)}</p>
        <ul className="reasons-list" style={{ marginTop: '0.75rem' }}>
          {detail.triage.reasons.map((reason) => (
            <li key={reason}>
              <Icon name="chevronRight" size={14} />
              {reason}
            </li>
          ))}
        </ul>
      </Card>

      {(detail.animal || detail.herd) && (
        <Card>
          <h2 className="section-heading">
            <Icon name="animal" size={17} />
            {t('reportDetail.healthHistoryHeading')}
          </h2>
          <p className="section-hint">
            {t(detail.animal ? 'reportDetail.healthHistoryHintAnimal' : 'reportDetail.healthHistoryHintHerd', {
              name: historyName,
            })}
          </p>
          <Link
            to={detail.animal ? `/animals/${detail.animal.id}/history` : `/herds/${detail.herd?.id}/history`}
            className="icon-link"
          >
            <Icon name="activity" size={14} />
            {t('reportDetail.viewFullHistory')}
          </Link>
        </Card>
      )}

      <EnvironmentalContextCard endpoint={`/health-reports/${detail.id}/weather`} />

      <Card>
        <h2 className="section-heading">
          <Icon name="stethoscope" size={17} />
          {t('reportDetail.assistanceHeading')}
        </h2>

        {detail.status === 'NEW' ? (
          <>
            <p className="section-hint">{t('reportDetail.notRequestedYet')}</p>
            <button type="button" onClick={() => void handleRequestAssistance()} disabled={requesting}>
              <Icon name="stethoscope" size={16} />
              {requesting ? t('common.requesting') : t('reportDetail.requestAssistance')}
            </button>
          </>
        ) : (
          <div className="status-stepper">
            {STATUS_STEPS.map((step, index) => (
              <div
                key={step.key}
                className={`status-stepper-item${index <= stepIndex ? ' status-stepper-item-done' : ''}`}
              >
                <span className="status-stepper-dot">
                  <Icon name={index < stepIndex ? 'checkCircle' : 'clock'} size={13} />
                </span>
                {t(step.labelKey)}
              </div>
            ))}
          </div>
        )}
        {actionError && <Alert variant="error">{actionError}</Alert>}
      </Card>

      {detail.status !== 'NEW' && (
        <Card>
          <h2 className="section-heading">
            <Icon name="activity" size={17} />
            {t('reportDetail.caseActivityHeading')}
          </h2>
          <CaseTimeline updates={detail.case_updates} />
        </Card>
      )}

      {(detail.diagnostic_referrals.length > 0 || detail.escalations.length > 0) && (
        <DiagnosticsEscalationCard report={detail} canManage={false} onUpdate={setDetail} />
      )}

      <Card>
        <h2 className="section-heading">
          <Icon name="camera" size={17} />
          {t('reportDetail.photosHeading')}
        </h2>
        <p className="section-hint">{t('reportDetail.photosHint')}</p>
        <MediaGallery media={detail.media} onDelete={handleDeleteMedia} deletingId={deletingMediaId} />
        <MediaUploader onUpload={handleUpload} />
      </Card>
    </div>
  )
}
