import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiClient } from '../api/apiClient'
import AlertCard from '../components/AlertCard'
import Alert from '../components/Alert'
import Card from '../components/Card'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import StatCard from '../components/StatCard'
import { useAuth } from '../context/AuthContext'
import type { AlertListItem, CaseEscalationListItem, DashboardSummary } from '../types'

/**
 * Official/Public Health landing page: community-level summary counts plus
 * the most severe/recent active early-warning alerts. Everything here reads
 * real `health_reports`/`alerts` data via GET /official/dashboard — nothing
 * is mocked or duplicated for this screen (see official_service.py).
 */
export default function OfficialDashboardPage() {
  const { t } = useTranslation()
  const { profile } = useAuth()
  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [refreshError, setRefreshError] = useState<string | null>(null)
  // Section G: open case escalations, fetched separately from the main
  // summary (that endpoint predates escalations and isn't worth widening
  // just for a count) — best-effort, stays null (card hidden) on failure.
  const [openEscalationCount, setOpenEscalationCount] = useState<number | null>(null)

  const load = useCallback(async (cancelled?: () => boolean) => {
    setError(null)
    try {
      const data = await apiClient.get<DashboardSummary>('/official/dashboard')
      if (cancelled?.()) return
      setSummary(data)
    } catch {
      if (cancelled?.()) return
      setError(t('officialDashboard.loadError'))
    } finally {
      if (!cancelled?.()) setLoading(false)
    }
  }, [t])

  useEffect(() => {
    // PHASE 1 fix (item 2, "missing loading cleanup"): guard the remaining
    // independent fetch against a late response after unmount/navigation.
    // (Jurisdiction is registered once at signup and read from `profile`
    // directly now — no separate fetch needed for it, per item 3.)
    let cancelled = false
    void load(() => cancelled)
    apiClient
      .get<CaseEscalationListItem[]>('/official/escalations?status=OPEN')
      .then((list) => {
        if (!cancelled) setOpenEscalationCount(list.length)
      })
      .catch(() => {
        if (!cancelled) setOpenEscalationCount(null)
      })
    return () => {
      cancelled = true
    }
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
      setRefreshError(t('officialDashboard.refreshFailed'))
    } finally {
      setRefreshing(false)
    }
  }

  return (
    <div className="page">
      <PageHeader title={t('officialDashboard.heading')} description={t('officialDashboard.description')}>
        <button type="button" className="button-secondary" onClick={() => void handleRefreshAlerts()} disabled={refreshing}>
          <Icon name="refresh" size={15} />
          {refreshing ? t('officialDashboard.refreshingAlerts') : t('officialDashboard.refreshAlerts')}
        </button>
      </PageHeader>

      {/* PHASE 1 (items 3/10): a single jurisdiction district, registered
          once at signup, shown read-only from `profile` — no fetch, no edit
          link. */}
      <p className="section-hint">
        {profile?.primary_district
          ? t('officialDashboard.showingDistrict', { district: profile.primary_district })
          : t('officialDashboard.showingEveryDistrict')}
      </p>

      {loading && <p className="loading-text">{t('common.loading')}</p>}
      {error && <Alert variant="error">{error}</Alert>}
      {refreshError && <Alert variant="error">{refreshError}</Alert>}

      {summary && (
        <>
          <div className="stat-card-grid">
            <StatCard icon="report" label={t('officialDashboard.totalReports')} value={summary.total_reports} tone="primary" />
            <StatCard icon="clock" label={t('officialDashboard.recentReports7d')} value={summary.recent_reports_7d} tone="accent" />
            <StatCard icon="stethoscope" label={t('officialDashboard.activeCases')} value={summary.active_cases} tone="primary" />
            <StatCard
              icon="alertTriangle"
              label={t('officialDashboard.highUrgentReports')}
              value={summary.high_urgent_reports}
              tone="accent"
            />
            <StatCard
              icon="bell"
              label={t('officialDashboard.activeAlerts')}
              value={summary.active_alerts}
              to="/official/alerts"
              tone="primary"
            />
            {openEscalationCount !== null && (
              <StatCard
                icon="alertTriangle"
                label={t('officialDashboard.openEscalatedCases')}
                value={openEscalationCount}
                to="/official/escalations"
                tone="accent"
              />
            )}
          </div>

          <div>
            <h2 className="section-heading">
              <Icon name="bell" size={17} />
              {t('officialDashboard.recentAlertsHeading')}
            </h2>
            {summary.recent_alerts.length === 0 ? (
              <EmptyState
                icon="bell"
                title={t('officialDashboard.noAlertsTitle')}
                description={t('officialDashboard.noAlertsDescription')}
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
              {t('officialDashboard.howItWorksHeading')}
            </h2>
            <p className="page-header-description">{t('officialDashboard.howItWorksBody')}</p>
            <p className="disclaimer-text">{t('officialDashboard.decisionSupportDisclaimer')}</p>
          </Card>
        </>
      )}
    </div>
  )
}
