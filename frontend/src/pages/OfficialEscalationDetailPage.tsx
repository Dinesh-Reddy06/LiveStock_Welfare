import { type ChangeEvent, type FormEvent, useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import { Badge } from '../components/Badge'
import Card from '../components/Card'
import Icon from '../components/Icon'
import UrgencyBadge from '../components/UrgencyBadge'
import type { CaseEscalationDetail, EscalationStatus, TriageLevel } from '../types'
import { ESCALATION_STATUS_TONE, escalationStatusLabel } from '../utils/recordStatus'

// Only the two forward states an official can move an escalation to — it
// always starts life OPEN (see CaseEscalationStatusUpdate on the backend).
const STATUS_OPTIONS: EscalationStatus[] = ['ACKNOWLEDGED', 'RESOLVED']

function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

/**
 * Escalation drill-down: why the case was escalated, the (non-identifying)
 * contributing report and location, and status management — same shape as
 * OfficialAlertDetailPage, for a single-case signal instead of a
 * population-level alert.
 */
export default function OfficialEscalationDetailPage() {
  const { t } = useTranslation()
  const { escalationId } = useParams<{ escalationId: string }>()

  const [detail, setDetail] = useState<CaseEscalationDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [updatingStatus, setUpdatingStatus] = useState(false)
  const [statusError, setStatusError] = useState<string | null>(null)
  const [resolutionNotes, setResolutionNotes] = useState('')
  const [pendingStatus, setPendingStatus] = useState<EscalationStatus | null>(null)

  const load = useCallback(async () => {
    if (!escalationId) return
    try {
      const loaded = await apiClient.get<CaseEscalationDetail>(`/official/escalations/${escalationId}`)
      setDetail(loaded)
      setError(null)
    } catch {
      setError(t('officialEscalationDetail.loadError'))
    } finally {
      setLoading(false)
    }
  }, [escalationId, t])

  useEffect(() => {
    void load()
  }, [load])

  function handleStatusPick(e: ChangeEvent<HTMLSelectElement>) {
    const status = e.target.value as EscalationStatus
    setPendingStatus(status)
  }

  async function handleStatusSubmit(e: FormEvent) {
    e.preventDefault()
    if (!escalationId || !pendingStatus) return
    setStatusError(null)
    setUpdatingStatus(true)
    try {
      const updated = await apiClient.put<CaseEscalationDetail>(`/official/escalations/${escalationId}/status`, {
        status: pendingStatus,
        resolution_notes: resolutionNotes.trim() || null,
      })
      setDetail(updated)
      setPendingStatus(null)
      setResolutionNotes('')
    } catch (err) {
      setStatusError(
        err instanceof ApiError ? String(err.detail ?? err.message) : t('officialEscalationDetail.updateFailed'),
      )
    } finally {
      setUpdatingStatus(false)
    }
  }

  if (loading) return <p className="loading-text">{t('common.loading')}</p>
  if (error || !detail) return <Alert variant="error">{error ?? t('officialEscalationDetail.notFound')}</Alert>

  const { escalation, report, location } = detail

  return (
    <div className="page page-narrow">
      <div>
        <Link to="/official/escalations" className="icon-link">
          <Icon name="arrowLeft" size={14} />
          {t('officialEscalationDetail.backToEscalations')}
        </Link>
        <h1 style={{ marginTop: '0.6rem' }}>
          <Icon name="alertTriangle" size={20} /> {t('officialEscalationDetail.headingInDistrict', { district: escalation.district })}
        </h1>
        <div className="severity-card-top" style={{ marginTop: '0.4rem' }}>
          {report?.triage_level && <UrgencyBadge level={report.triage_level as TriageLevel} size="lg" />}
          <Badge tone={ESCALATION_STATUS_TONE[escalation.status]}>{escalationStatusLabel(t, escalation.status)}</Badge>
        </div>
      </div>

      {location && (
        <p className="section-hint">
          <Icon name="mapPin" size={13} /> {location.village}
          {location.block ? `, ${location.block}` : ''}, {location.district}, {location.state}
        </p>
      )}

      <Card>
        <h2 className="section-heading">
          <Icon name="info" size={17} />
          {t('officialEscalationDetail.whyHeading')}
        </h2>
        <p>{escalation.reason}</p>
        <p className="section-hint">
          {t('officialEscalationDetail.escalatedByOn', {
            name: escalation.escalated_by_name ?? t('officialEscalationDetail.aVeterinarian'),
            date: formatDateTime(escalation.created_at),
          })}
        </p>
        {escalation.resolution_notes && (
          <p>
            <strong>{t('officialEscalationDetail.resolutionNotesLabel')}</strong> {escalation.resolution_notes}
          </p>
        )}
      </Card>

      {report && (
        <Card>
          <h2 className="section-heading">
            <Icon name="report" size={17} />
            {t('officialEscalationDetail.caseSummaryHeading')}
          </h2>
          <p className="section-hint">{t('officialEscalationDetail.caseSummaryHint')}</p>
          <div className="alert-window-row">
            <div className="alert-window-item">
              <span className="alert-window-item-label">{t('officialEscalationDetail.colAnimalType')}</span>
              <span className="alert-window-item-value">{report.animal_type}</span>
            </div>
            <div className="alert-window-item">
              <span className="alert-window-item-label">{t('officialEscalationDetail.colAffected')}</span>
              <span className="alert-window-item-value">{report.affected_count}</span>
            </div>
            <div className="alert-window-item">
              <span className="alert-window-item-label">{t('officialEscalationDetail.colDeaths')}</span>
              <span className="alert-window-item-value">{report.death_count}</span>
            </div>
            {report.condition_trend && (
              <div className="alert-window-item">
                <span className="alert-window-item-label">{t('officialEscalationDetail.colTrend')}</span>
                <span className="alert-window-item-value">{report.condition_trend}</span>
              </div>
            )}
          </div>
        </Card>
      )}

      <Card>
        <h2 className="section-heading">
          <Icon name="checkCircle" size={17} />
          {t('officialEscalationDetail.manageHeading')}
        </h2>
        {statusError && <Alert variant="error">{statusError}</Alert>}
        {escalation.status === 'RESOLVED' ? (
          <p className="section-hint">{t('officialEscalationDetail.alreadyResolved')}</p>
        ) : (
          <form onSubmit={(e) => void handleStatusSubmit(e)} className="form">
            <label htmlFor="escalation-status-select">
              {t('officialEscalationDetail.moveTo')}
              <select
                id="escalation-status-select"
                value={pendingStatus ?? ''}
                onChange={handleStatusPick}
                disabled={updatingStatus}
              >
                <option value="" disabled>
                  {t('officialEscalationDetail.selectStatus')}
                </option>
                {STATUS_OPTIONS.filter((s) => s !== escalation.status).map((status) => (
                  <option key={status} value={status}>
                    {escalationStatusLabel(t, status)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t('officialEscalationDetail.resolutionNotesOptional')}
              <textarea
                value={resolutionNotes}
                onChange={(e) => setResolutionNotes(e.target.value)}
                rows={2}
                placeholder={t('officialEscalationDetail.resolutionNotesPlaceholder')}
              />
            </label>
            <div className="form-actions">
              <button type="submit" disabled={updatingStatus || !pendingStatus}>
                <Icon name="checkCircle" size={16} />
                {updatingStatus ? t('common.saving') : t('officialEscalationDetail.updateStatus')}
              </button>
            </div>
          </form>
        )}
      </Card>
    </div>
  )
}
