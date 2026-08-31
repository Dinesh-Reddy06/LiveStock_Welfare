import { type ChangeEvent, useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import { Badge } from '../components/Badge'
import Card from '../components/Card'
import EnvironmentalContextCard from '../components/EnvironmentalContextCard'
import Icon from '../components/Icon'
import RiskBadge from '../components/RiskBadge'
import UrgencyBadge from '../components/UrgencyBadge'
import type { AlertDetail, AlertStatus, TriageLevel } from '../types'
import { ALERT_STATUS_TONE, ALERT_TYPE_ICON, alertStatusLabel, alertTypeLabel, formatDateTime } from '../utils/alertMeta'

const STATUS_OPTIONS: AlertStatus[] = ['ACTIVE', 'INVESTIGATING', 'RESOLVED']

/**
 * Alert drill-down: explains what pattern was detected, why (the specific
 * rule-based signals that fired), which area, how many reports, and the
 * severity/trend — plus the contributing reports themselves (PII-free —
 * see ContributingReportSummary) and status management.
 */
export default function OfficialAlertDetailPage() {
  const { t } = useTranslation()
  const { alertId } = useParams<{ alertId: string }>()

  const [detail, setDetail] = useState<AlertDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [updatingStatus, setUpdatingStatus] = useState(false)
  const [statusError, setStatusError] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!alertId) return
    try {
      const loaded = await apiClient.get<AlertDetail>(`/official/alerts/${alertId}`)
      setDetail(loaded)
      setError(null)
    } catch {
      setError(t('officialAlertDetail.loadError'))
    } finally {
      setLoading(false)
    }
  }, [alertId, t])

  useEffect(() => {
    void load()
  }, [load])

  async function handleStatusChange(e: ChangeEvent<HTMLSelectElement>) {
    if (!alertId) return
    const status = e.target.value as AlertStatus
    setStatusError(null)
    setUpdatingStatus(true)
    try {
      const updated = await apiClient.put<AlertDetail>(`/official/alerts/${alertId}/status`, { status })
      setDetail(updated)
    } catch (err) {
      setStatusError(err instanceof ApiError ? String(err.detail ?? err.message) : t('officialAlertDetail.statusUpdateFailed'))
    } finally {
      setUpdatingStatus(false)
    }
  }

  if (loading) return <p className="loading-text">{t('common.loading')}</p>
  if (error || !detail) return <Alert variant="error">{error ?? t('officialAlertDetail.notFound')}</Alert>

  return (
    <div className="page page-narrow">
      <div>
        <Link to="/official/alerts" className="icon-link">
          <Icon name="arrowLeft" size={14} />
          {t('officialAlertDetail.backToAlerts')}
        </Link>
        <h1 style={{ marginTop: '0.6rem' }}>
          <Icon name={ALERT_TYPE_ICON[detail.alert_type]} size={20} /> {alertTypeLabel(t, detail.alert_type)}
        </h1>
        <div className="severity-card-top" style={{ marginTop: '0.4rem' }}>
          <RiskBadge level={detail.risk_level} size="lg" />
          <Badge tone={ALERT_STATUS_TONE[detail.status]}>{alertStatusLabel(t, detail.status)}</Badge>
        </div>
      </div>

      {detail.location && (
        <p className="section-hint">
          <Icon name="mapPin" size={13} /> {detail.location.village}
          {detail.location.block ? `, ${detail.location.block}` : ''}, {detail.location.district}, {detail.location.state}
        </p>
      )}

      <Card>
        <h2 className="section-heading">
          <Icon name="info" size={17} />
          {t('officialAlertDetail.whatAndWhyHeading')}
        </h2>
        <p>{detail.description}</p>
        <ul className="reasons-list" style={{ marginTop: '0.5rem' }}>
          {detail.signals.map((signal) => (
            <li key={signal}>
              <Icon name="chevronRight" size={14} />
              {signal}
            </li>
          ))}
        </ul>
        <div className="alert-window-row">
          <div className="alert-window-item">
            <span className="alert-window-item-label">{t('officialAlertDetail.reportsInvolved')}</span>
            <span className="alert-window-item-value">{detail.report_count}</span>
          </div>
          <div className="alert-window-item">
            <span className="alert-window-item-label">{t('officialAlertDetail.riskScore')}</span>
            <span className="alert-window-item-value">{detail.risk_score.toFixed(0)} / 100</span>
          </div>
          {detail.window_start && (
            <div className="alert-window-item">
              <span className="alert-window-item-label">{t('officialAlertDetail.earliestReport')}</span>
              <span className="alert-window-item-value">{formatDateTime(detail.window_start)}</span>
            </div>
          )}
          {detail.window_end && (
            <div className="alert-window-item">
              <span className="alert-window-item-label">{t('officialAlertDetail.latestReport')}</span>
              <span className="alert-window-item-value">{formatDateTime(detail.window_end)}</span>
            </div>
          )}
        </div>
      </Card>

      <EnvironmentalContextCard endpoint={`/official/alerts/${detail.id}/weather`} />

      <Card>
        <h2 className="section-heading">
          <Icon name="checkCircle" size={17} />
          {t('officialAlertDetail.manageHeading')}
        </h2>
        {statusError && <Alert variant="error">{statusError}</Alert>}
        <div className="alert-status-form">
          <label htmlFor="alert-status-select" className="section-hint" style={{ margin: 0 }}>
            {t('officialAlertDetail.statusLabel')}
          </label>
          <select id="alert-status-select" value={detail.status} onChange={(e) => void handleStatusChange(e)} disabled={updatingStatus}>
            {STATUS_OPTIONS.map((status) => (
              <option key={status} value={status}>
                {alertStatusLabel(t, status)}
              </option>
            ))}
          </select>
        </div>
        <p className="section-hint" style={{ marginTop: '0.5rem' }}>
          {t('officialAlertDetail.statusHint')}
        </p>
      </Card>

      <Card>
        <h2 className="section-heading">
          <Icon name="report" size={17} />
          {t('officialAlertDetail.contributingReportsHeading')}
        </h2>
        <p className="section-hint">{t('officialAlertDetail.contributingReportsHint')}</p>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>{t('officialAlertDetail.colAnimalType')}</th>
                <th>{t('officialAlertDetail.colAffected')}</th>
                <th>{t('officialAlertDetail.colDeaths')}</th>
                <th>{t('officialAlertDetail.colTriageLevel')}</th>
                <th>{t('officialAlertDetail.colTrend')}</th>
                <th>{t('officialAlertDetail.colReported')}</th>
              </tr>
            </thead>
            <tbody>
              {detail.contributing_reports.map((r) => (
                <tr key={r.id}>
                  <td data-label={t('officialAlertDetail.colAnimalType')}>{r.animal_type}</td>
                  <td data-label={t('officialAlertDetail.colAffected')}>{r.affected_count}</td>
                  <td data-label={t('officialAlertDetail.colDeaths')}>{r.death_count}</td>
                  <td data-label={t('officialAlertDetail.colTriageLevel')}>
                    {r.triage_level ? <UrgencyBadge level={r.triage_level as TriageLevel} /> : '—'}
                  </td>
                  <td data-label={t('officialAlertDetail.colTrend')}>{r.condition_trend ?? '—'}</td>
                  <td data-label={t('officialAlertDetail.colReported')}>{formatDateTime(r.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}
