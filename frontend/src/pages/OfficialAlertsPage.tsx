import { useCallback, useEffect, useState } from 'react'

import { apiClient } from '../api/apiClient'
import AlertCard from '../components/AlertCard'
import Alert from '../components/Alert'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import type { AlertListItem, AlertStatus } from '../types'

const STATUS_FILTERS: { value: AlertStatus | 'ALL'; label: string }[] = [
  { value: 'ALL', label: 'All' },
  { value: 'ACTIVE', label: 'Active' },
  { value: 'INVESTIGATING', label: 'Investigating' },
  { value: 'RESOLVED', label: 'Resolved' },
]

/** Full early-warning alert queue, prioritized by severity then recency
 * (see official_service.list_alerts / _sort_by_severity_then_recency),
 * with an optional status filter. */
export default function OfficialAlertsPage() {
  const [statusFilter, setStatusFilter] = useState<AlertStatus | 'ALL'>('ALL')
  const [alerts, setAlerts] = useState<AlertListItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [refreshError, setRefreshError] = useState<string | null>(null)

  const load = useCallback(async (status: AlertStatus | 'ALL') => {
    setLoading(true)
    setError(null)
    try {
      const query = status === 'ALL' ? '' : `?status=${status}`
      const list = await apiClient.get<AlertListItem[]>(`/official/alerts${query}`)
      setAlerts(list)
    } catch {
      setError('Could not load alerts. Please check your connection and try again.')
    } finally {
      setLoading(false)
    }
  }, [])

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
      setRefreshError('Could not refresh alerts. Please try again.')
    } finally {
      setRefreshing(false)
    }
  }

  return (
    <div className="page">
      <PageHeader
        title="Early-warning alerts"
        description="Community-level patterns detected across real farmer reports — symptom clusters, elevated mortality, and unusual increases in report volume."
      >
        <button type="button" className="button-secondary" onClick={() => void handleRefreshAlerts()} disabled={refreshing}>
          <Icon name="refresh" size={15} />
          {refreshing ? 'Refreshing…' : 'Refresh alerts'}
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
            {filter.label}
          </button>
        ))}
      </div>

      {loading && <p className="loading-text">Loading…</p>}
      {error && <Alert variant="error">{error}</Alert>}
      {refreshError && <Alert variant="error">{refreshError}</Alert>}

      {!loading && !error && alerts.length === 0 && (
        <EmptyState
          icon="bell"
          title="No alerts"
          description="No early-warning alerts match this filter right now."
        />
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
