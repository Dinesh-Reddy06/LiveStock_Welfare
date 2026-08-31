import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiClient } from '../api/apiClient'
import AlertCard from '../components/AlertCard'
import Alert from '../components/Alert'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import type { AlertListItem, AlertStatus } from '../types'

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
  const [alerts, setAlerts] = useState<AlertListItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [refreshError, setRefreshError] = useState<string | null>(null)

  const load = useCallback(
    async (status: AlertStatus | 'ALL') => {
      setLoading(true)
      setError(null)
      try {
        const query = status === 'ALL' ? '' : `?status=${status}`
        const list = await apiClient.get<AlertListItem[]>(`/official/alerts${query}`)
        setAlerts(list)
      } catch {
        setError(t('officialAlerts.loadError'))
      } finally {
        setLoading(false)
      }
    },
    [t],
  )

  useEffect(() => {
    void load(statusFilter)
  }, [load, statusFilter])

  async function handleRefreshAlerts() {
    setRefreshError(null)
    setRefreshing(true)
    try {
      await apiClient.post<AlertListItem[]>('/official/alerts/recompute', {})
      await load(statusFilter)
    } catch {
      setRefreshError(t('officialAlerts.refreshFailed'))
    } finally {
      setRefreshing(false)
    }
  }

  return (
    <div className="page">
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
