import { useCallback, useEffect, useState } from 'react'

import { apiClient } from '../api/apiClient'
import AlertCard from '../components/AlertCard'
import Alert from '../components/Alert'
import Card from '../components/Card'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import StatCard from '../components/StatCard'
import type { AlertListItem, DashboardSummary } from '../types'

/**
 * Official/Public Health landing page: community-level summary counts plus
 * the most severe/recent active early-warning alerts. Everything here reads
 * real `health_reports`/`alerts` data via GET /official/dashboard — nothing
 * is mocked or duplicated for this screen (see official_service.py).
 */
export default function OfficialDashboardPage() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [refreshError, setRefreshError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const data = await apiClient.get<DashboardSummary>('/official/dashboard')
      setSummary(data)
    } catch {
      setError('Could not load the dashboard. Please check your connection and try again.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  async function handleRefreshAlerts() {
    setRefreshError(null)
    setRefreshing(true)
    try {
      // Re-runs the early-warning engine across every location with recent
      // activity — the same detection that already runs automatically
      // after each new report, exposed here for an on-demand refresh (e.g.
      // right after seeding demo data).
      await apiClient.post<AlertListItem[]>('/official/alerts/recompute', {})
      await load()
    } catch {
      setRefreshError('Could not refresh alerts. Please try again.')
    } finally {
      setRefreshing(false)
    }
  }

  return (
    <div className="page">
      <PageHeader
        title="Community surveillance"
        description="Community-level report activity and early-warning alerts, generated from real farmer-submitted reports."
      >
        <button type="button" className="button-secondary" onClick={() => void handleRefreshAlerts()} disabled={refreshing}>
          <Icon name="refresh" size={15} />
          {refreshing ? 'Refreshing…' : 'Refresh alerts'}
        </button>
      </PageHeader>

      {loading && <p className="loading-text">Loading…</p>}
      {error && <Alert variant="error">{error}</Alert>}
      {refreshError && <Alert variant="error">{refreshError}</Alert>}

      {summary && (
        <>
          <div className="stat-card-grid">
            <StatCard icon="report" label="Total reports" value={summary.total_reports} tone="primary" />
            <StatCard icon="clock" label="Reports in last 7 days" value={summary.recent_reports_7d} tone="accent" />
            <StatCard icon="stethoscope" label="Active cases" value={summary.active_cases} tone="primary" />
            <StatCard icon="alertTriangle" label="High / urgent reports" value={summary.high_urgent_reports} tone="accent" />
            <StatCard icon="bell" label="Active alerts" value={summary.active_alerts} to="/official/alerts" tone="primary" />
          </div>

          <div>
            <h2 className="section-heading">
              <Icon name="bell" size={17} />
              Recent alerts
            </h2>
            {summary.recent_alerts.length === 0 ? (
              <EmptyState
                icon="bell"
                title="No alerts yet"
                description="As reports accumulate, this early-warning engine watches for symptom clusters, elevated mortality, and unusual increases in reporting across each area. Nothing unusual has been detected so far."
              />
            ) : (
              <div className="alert-grid">
                {summary.recent_alerts.map((alert) => (
                  <AlertCard key={alert.id} alert={alert} />
                ))}
              </div>
            )}
          </div>

          <Card>
            <h2 className="section-heading">
              <Icon name="shield" size={18} />
              How this dashboard works
            </h2>
            <p className="page-header-description">
              A separate, complementary early-warning engine watches every farmer-submitted report for
              patterns a single report can&apos;t show on its own — several reports in one area sharing a
              symptom, an unusual spike in report volume, or elevated mortality. It never replaces the
              individual triage guidance a farmer receives; it only looks across reports for signals worth an
              official&apos;s attention.
            </p>
            <p className="disclaimer-text">
              This is decision support, not a diagnosis or an official case count — always verify in the
              field before acting.
            </p>
          </Card>
        </>
      )}
    </div>
  )
}
