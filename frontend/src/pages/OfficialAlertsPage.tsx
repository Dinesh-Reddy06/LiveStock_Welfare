import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useOfficialAlerts, useRecomputeAlerts } from '../api/hooks'
import AlertCard from '../components/AlertCard'
import Alert from '../components/Alert'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import type { AlertStatus } from '../types'

const STATUS_FILTERS: { value: AlertStatus | 'ALL'; labelKey: string }[] = [
  { value: 'ALL', labelKey: 'officialAlerts.filterAll' },
  { value: 'ACTIVE', labelKey: 'alertStatus.ACTIVE' },
  { value: 'INVESTIGATING', labelKey: 'alertStatus.INVESTIGATING' },
  { value: 'RESOLVED', labelKey: 'alertStatus.RESOLVED' },
]

/** Full early-warning alert queue, prioritized by severity then recency
 * (see official_service.list_alerts / _sort_by_severity_then_recency),
 * with an optional status filter. */
export default function OfficialAlertsPage() {
  const { t } = useTranslation()
  const [statusFilter, setStatusFilter] = useState<AlertStatus | 'ALL'>('ALL')
  // One cache entry per status filter, so flipping between ALL / ACTIVE /
  // RESOLVED after the first visit is instant and issues no request.
  const { data: alerts = [], isPending, isError } = useOfficialAlerts(
    statusFilter === 'ALL' ? undefined : statusFilter,
  )
  const recompute = useRecomputeAlerts()
  const [refreshError, setRefreshError] = useState<string | null>(null)

  const loading = isPending
  const error = isError ? t('officialAlerts.loadError') : null
  const refreshing = recompute.isPending

  async function handleRefreshAlerts() {
    setRefreshError(null)
    try {
      // Invalidates every official alert view, including whichever filter
      // is currently selected here.
      await recompute.mutateAsync()
    } catch {
      setRefreshError(t('officialAlerts.refreshFailed'))
    }
  }

  return (
    <div className="page surveillance-alerts-page">
      <PageHeader title={t('officialAlerts.heading')} description={t('officialAlerts.description')}>
        <button type="button" className="button-secondary" onClick={() => void handleRefreshAlerts()} disabled={refreshing}>
          <Icon name="refresh" size={15} />
          {refreshing ? t('officialAlerts.refreshingAlerts') : t('officialAlerts.refreshAlerts')}
        </button>
      </PageHeader>

      <div className="filter-chip-row" role="group" aria-label="Filter by status">
        {STATUS_FILTERS.map((filter) => (
          <button
            key={filter.value}
            type="button"
            className={`filter-chip${statusFilter === filter.value ? ' filter-chip-active' : ''}`}
            onClick={() => setStatusFilter(filter.value)}
          >
            {t(filter.labelKey)}
          </button>
        ))}
      </div>

      {loading && <p className="loading-text">{t('common.loading')}</p>}
      {error && <Alert variant="error">{error}</Alert>}
      {refreshError && <Alert variant="error">{refreshError}</Alert>}

      {!loading && !error && alerts.length === 0 && (
        <EmptyState icon="bell" title={t('officialAlerts.emptyTitle')} description={t('officialAlerts.emptyDescription')} />
      )}

      {alerts.length > 0 && (
        <div className="alert-grid">
          {alerts.map((alert) => (
            <AlertCard key={alert.id} alert={alert} />
          ))}
        </div>
      )}
    </div>
  )
}
