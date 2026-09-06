import { type FormEvent, useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import { AnimalTypeBadge, Badge } from '../components/Badge'
import Card from '../components/Card'
import CaseTimeline from '../components/CaseTimeline'
import DiagnosticsEscalationCard from '../components/DiagnosticsEscalationCard'
import EnvironmentalContextCard from '../components/EnvironmentalContextCard'
import Icon from '../components/Icon'
import MediaGallery from '../components/MediaGallery'
import UrgencyBadge from '../components/UrgencyBadge'
import type { HealthReportDetail } from '../types'
import { STATUS_BADGE_TONE, statusLabel } from '../utils/caseStatus'
import { symptomLabel } from '../utils/symptomLabels'

/** Veterinarian's full review of a single case: report details, affected
 * animal/herd, symptoms, evaluation result and explanation, attached media,
 * claim/status actions, and — once claimed — the farmer's contact number.
 * A dedicated page, deliberately separate from the farmer's own report
 * view (ReportDetailPage.tsx), even though both call the same shared
 * GET /health-reports/{id} endpoint (field-level access is decided
 * server-side per caller). */
export default function VetCaseDetailPage() {
  const { t } = useTranslation()
  const { reportId } = useParams<{ reportId: string }>()

  const [detail, setDetail] = useState<HealthReportDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [claiming, setClaiming] = useState(false)
  const [updatingStatus, setUpdatingStatus] = useState(false)
  const [notes, setNotes] = useState('')
  const [actionError, setActionError] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!reportId) return
    try {
      const loaded = await apiClient.get<HealthReportDetail>(`/health-reports/${reportId}`)
      setDetail(loaded)
      setError(null)
    } catch {
      setError(t('vetCaseDetail.loadError'))
    } finally {
      setLoading(false)
    }
  }, [reportId, t])

  useEffect(() => {
    void load()
  }, [load])

  async function handleClaim() {
    if (!reportId) return
    setActionError(null)
    setClaiming(true)
    try {
      const updated = await apiClient.post<HealthReportDetail>(`/vet/cases/${reportId}/claim`, {})
      setDetail(updated)
    } catch (err) {
      setActionError(err instanceof ApiError ? String(err.detail ?? err.message) : t('vetCaseDetail.claimFailed'))
    } finally {
      setClaiming(false)
    }
  }

  async function handleStatusUpdate(e: FormEvent, status: 'INVESTIGATING' | 'RESOLVED') {
    e.preventDefault()
    if (!reportId) return
    setActionError(null)
    setUpdatingStatus(true)
    try {
      const updated = await apiClient.put<HealthReportDetail>(`/vet/cases/${reportId}/status`, {
        status,
        notes: notes.trim() || null,
      })
      setDetail(updated)
      setNotes('')
    } catch (err) {
      setActionError(err instanceof ApiError ? String(err.detail ?? err.message) : t('vetCaseDetail.statusUpdateFailed'))
    } finally {
      setUpdatingStatus(false)
    }
  }

  if (loading) return <p className="loading-text">{t('common.loading')}</p>
  if (error || !detail) return <Alert variant="error">{error ?? t('vetCaseDetail.notFound')}</Alert>

  const isUnclaimed = detail.status === 'UNDER_REVIEW' && !detail.assigned_vet_id
  const isMine = Boolean(detail.assigned_vet_id) && detail.status !== 'RESOLVED'

  return (
    <div className="page page-narrow">
      <div>
        <Link to="/vet/cases" className="icon-link">
          <Icon name="arrowLeft" size={14} />
          {t('vetCaseDetail.backToCases')}
        </Link>
        <h1 style={{ marginTop: '0.6rem' }}>
          {t('vetCaseDetail.caseHeading', { animalType: detail.animal_type, count: detail.affected_count })}
          {detail.death_count > 0 ? t('vetCaseDetail.deathsSuffix', { count: detail.death_count }) : ''}
        </h1>
        <div className="severity-card-top" style={{ marginTop: '0.4rem' }}>
          <UrgencyBadge level={detail.triage.triage_level} size="lg" />
          <Badge tone={STATUS_BADGE_TONE[detail.status]}>{statusLabel(t, detail.status)}</Badge>
        </div>
      </div>

      {actionError && <Alert variant="error">{actionError}</Alert>}

      {isUnclaimed && (
        <Card className="vet-cta-card vet-cta-card-prominent">
          <div className="vet-cta-icon">
            <Icon name="stethoscope" size={22} />
          </div>
          <div className="vet-cta-body">
            <h2>{t('vetCaseDetail.unclaimedTitle')}</h2>
            <p>{t('vetCaseDetail.unclaimedBody')}</p>
          </div>
          <button type="button" onClick={() => void handleClaim()} disabled={claiming}>
            <Icon name="checkCircle" size={16} />
            {claiming ? t('common.claiming') : t('vetCaseDetail.claimThisCase')}
          </button>
        </Card>
      )}

      <Card>
        <h2 className="section-heading">
          <Icon name="user" size={17} />
          {t('vetCaseDetail.reporterHeading')}
        </h2>
        <p>{detail.reporter.full_name}</p>
        {detail.reporter.phone_number ? (
          <p className="contact-row">
            <Icon name="phone" size={15} />
            <a href={`tel:${detail.reporter.phone_number}`}>{detail.reporter.phone_number}</a>
          </p>
        ) : (
          <p className="section-hint">
            {isUnclaimed ? t('vetCaseDetail.contactAfterClaim') : t('vetCaseDetail.noPhoneOnFile')}
          </p>
        )}
        <p className="section-hint">
          <Icon name="mapPin" size={13} /> {detail.location.village}, {detail.location.block ? `${detail.location.block}, ` : ''}
          {detail.location.district}, {detail.location.state}
        </p>
      </Card>

      {(detail.animal || detail.herd) && (
        <Card>
          <h2 className="section-heading">
            <Icon name="animal" size={17} />
            {detail.animal ? t('vetCaseDetail.animalRecordHeading') : t('vetCaseDetail.herdRecordHeading')}
          </h2>
          {detail.animal && (
            <p>
              {detail.animal.name_or_tag || t('common.unnamed')} <AnimalTypeBadge type={detail.animal.animal_type} />
            </p>
          )}
          {detail.herd && (
            <p>
              {detail.herd.herd_name || t('vetCaseDetail.unnamedHerd')} <AnimalTypeBadge type={detail.herd.animal_type} /> —{' '}
              {t('vetCaseDetail.totalAnimals', { count: detail.herd.total_count })}
            </p>
          )}
          <Link
            to={detail.animal ? `/animals/${detail.animal.id}/history` : `/herds/${detail.herd?.id}/history`}
            className="icon-link"
          >
            <Icon name="activity" size={14} />
            {t('vetCaseDetail.viewHistoryAndRecord')}
          </Link>
        </Card>
      )}

      <Card>
        <h2 className="section-heading">
          <Icon name="activity" size={17} />
          {t('vetCaseDetail.evaluationHeading')}
        </h2>
        <p className="section-hint">
          {t('vetCaseDetail.symptomsReported', {
            symptoms:
              detail.symptoms.length > 0
                ? detail.symptoms.map((code) => symptomLabel(t, code)).join(', ')
                : t('vetCaseDetail.noSymptomsRecorded'),
          })}
        </p>
        {detail.condition_trend && (
          <p className="section-hint">{t('vetCaseDetail.conditionTrendLabel', { trend: detail.condition_trend })}</p>
        )}
        {detail.description && <p>{detail.description}</p>}
        <ul className="reasons-list" style={{ marginTop: '0.5rem' }}>
          {detail.triage.reasons.map((reason) => (
            <li key={reason}>
              <Icon name="chevronRight" size={14} />
              {reason}
            </li>
          ))}
        </ul>
      </Card>

      <EnvironmentalContextCard endpoint={`/health-reports/${detail.id}/weather`} />

      <Card>
        <h2 className="section-heading">
          <Icon name="camera" size={17} />
          {t('vetCaseDetail.photosHeading')}
        </h2>
        <MediaGallery media={detail.media} />
      </Card>

      <DiagnosticsEscalationCard report={detail} canManage={isMine} onUpdate={setDetail} />

      {isMine && (
        <Card>
          <h2 className="section-heading">
            <Icon name="checkCircle" size={17} />
            {t('vetCaseDetail.updateStatusHeading')}
          </h2>
          <form className="form">
            <label>
              {t('vetCaseDetail.notesOptional')}
              <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} />
            </label>
            <div className="form-actions">
              {detail.status === 'INVESTIGATING' && (
                <button
                  type="button"
                  onClick={(e) => void handleStatusUpdate(e, 'RESOLVED')}
                  disabled={updatingStatus}
                >
                  <Icon name="checkCircle" size={16} />
                  {updatingStatus ? t('common.saving') : t('vetCaseDetail.markResolved')}
                </button>
              )}
            </div>
          </form>
        </Card>
      )}

      <Card>
        <h2 className="section-heading">
          <Icon name="clock" size={17} />
          {t('vetCaseDetail.caseActivityHeading')}
        </h2>
        <CaseTimeline updates={detail.case_updates} />
      </Card>
    </div>
  )
}
