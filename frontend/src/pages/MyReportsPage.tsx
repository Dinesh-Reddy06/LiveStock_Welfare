import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient } from '../api/apiClient'
import Alert from '../components/Alert'
import { Badge } from '../components/Badge'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import UrgencyBadge from '../components/UrgencyBadge'
import type { HealthReportListItem } from '../types'
import { STATUS_BADGE_TONE, statusLabel } from '../utils/caseStatus'
import { listQueuedReports, removeQueuedReport, syncQueuedReports, type QueuedHealthReport } from '../utils/offlineQueue'
import { useOnlineStatus } from '../utils/useOnlineStatus'

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

export default function MyReportsPage() {
  const { t } = useTranslation()
  const isOnline = useOnlineStatus()
  const [reports, setReports] = useState<HealthReportListItem[]>([])
  const [queued, setQueued] = useState<QueuedHealthReport[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [syncing, setSyncing] = useState(false)

  const load = useCallback(async () => {
    try {
      const list = await apiClient.get<HealthReportListItem[]>('/health-reports/me')
      setReports(list)
      setError(null)
    } catch {
      setError(t('myReports.loadError'))
    } finally {
      setLoading(false)
    }
  }, [t])

  useEffect(() => {
    void load()
    setQueued(listQueuedReports())
  }, [load])

  async function handleSyncNow() {
    setSyncing(true)
    try {
      await syncQueuedReports()
      setQueued(listQueuedReports())
      await load()
    } finally {
      setSyncing(false)
    }
  }

  function handleDiscardQueued(localId: string) {
    removeQueuedReport(localId)
    setQueued(listQueuedReports())
  }

  return (
    <div className="page">
      <PageHeader
        title={t('myReports.heading')}
        description={t('myReports.description')}
        actionTo="/report"
        actionLabel={t('myReports.newReport')}
        actionIcon="plus"
      />

      {/* PWA offline queue: reports saved on this device but not yet
          actually submitted — the "local vs. submitted" distinction the
          brief calls for. Never shown mixed in with real reports below as
          if they were the same thing; no triage result is shown for these
          because none has been computed yet (see offlineQueue.ts). */}
      {queued.length > 0 && (
        <div>
          <h2 className="section-heading">
            <Icon name="clock" size={17} />
            {t('myReports.pendingSyncHeading', { count: queued.length })}
          </h2>
          {isOnline && (
            <p className="section-hint">
              <button type="button" className="button-link" onClick={() => void handleSyncNow()} disabled={syncing}>
                {syncing ? t('myReports.syncing') : t('myReports.syncNow')}
              </button>
            </p>
          )}
          <div className="case-list">
            {queued.map((item) => (
              <div key={item.localId} className="case-list-item">
                <div className="case-list-item-main">
                  <div className="case-list-item-top">
                    <Badge tone="neutral">{t('myReports.notYetSubmitted')}</Badge>
                  </div>
                  <p className="case-list-item-title">
                    {t('myReports.caseTitle', { animalType: item.payload.animal_type, count: item.payload.affected_count })}
                    {item.payload.death_count > 0 ? t('myReports.deathsSuffix', { count: item.payload.death_count }) : ''}
                  </p>
                  <p className="case-list-item-meta">
                    {t('myReports.savedOn', { location: item.locationLabel, date: formatDate(item.queuedAt) })}
                  </p>
                  {item.lastError && <p className="notification-panel-error">{item.lastError}</p>}
                </div>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => handleDiscardQueued(item.localId)}
                  aria-label={t('myReports.discardAria')}
                >
                  <Icon name="trash" size={15} />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {loading && <p className="loading-text">{t('common.loading')}</p>}
      {error && <Alert variant="error">{error}</Alert>}

      {!loading && !error && reports.length === 0 && queued.length === 0 && (
        <EmptyState
          icon="report"
          title={t('myReports.emptyTitle')}
          description={t('myReports.emptyDescription')}
          actionTo="/report"
          actionLabel={t('myReports.emptyAction')}
        />
      )}

      {reports.length > 0 && (
        <div className="case-list">
          {reports.map((report) => (
            <Link key={report.id} to={`/reports/${report.id}`} className="case-list-item">
              <div className="case-list-item-main">
                <div className="case-list-item-top">
                  <UrgencyBadge level={report.triage_level} />
                  <Badge tone={STATUS_BADGE_TONE[report.status]}>{statusLabel(t, report.status)}</Badge>
                </div>
                <p className="case-list-item-title">
                  {t('myReports.caseTitle', { animalType: report.animal_type, count: report.affected_count })}
                  {report.death_count > 0 ? t('myReports.deathsSuffix', { count: report.death_count }) : ''}
                </p>
                <p className="case-list-item-meta">{formatDate(report.created_at)}</p>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}
