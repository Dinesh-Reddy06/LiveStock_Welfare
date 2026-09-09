import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useOfficialDashboard, useOfficialEscalations, useRecomputeAlerts } from '../api/hooks'
import AlertCard from '../components/AlertCard'
import Alert from '../components/Alert'
import Card from '../components/Card'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import StatCard from '../components/StatCard'
import { useAuth } from '../context/AuthContext'

/**
 * Official/Public Health landing page: community-level summary counts plus
 * the most severe/recent active early-warning alerts. Everything here reads
 * real `health_reports`/`alerts` data via GET /official/dashboard — nothing
 * is mocked or duplicated for this screen (see official_service.py).
 */
export default function OfficialDashboardPage() {
  const { t } = useTranslation()
  const { profile } = useAuth()
  // Two independent queries: the summary and the open-escalation count.
  // Each renders as soon as it arrives, so a slow escalations call never
  // holds up the summary tiles — and neither blocks the page chrome.
  const { data: summary, isPending, isError } = useOfficialDashboard()
  const escalations = useOfficialEscalations('OPEN')
  const recompute = useRecomputeAlerts()
  const [refreshError, setRefreshError] = useState<string | null>(null)

  const loading = isPending
  const error = isError ? t('officialDashboard.loadError') : null
  const refreshing = recompute.isPending
  // Best-effort: the card is simply hidden if this count is unavailable.
  const openEscalationCount = escalations.data?.length ?? null

  async function handleRefreshAlerts() {
    setRefreshError(null)
    try {
      // Re-runs the early-warning engine across every location with recent
      // activity — the same detection that already runs automatically after
      // each new report, exposed here for an on-demand refresh. The mutation
      // invalidates every official view, so the summary below refreshes
      // itself without this page reloading.
      await recompute.mutateAsync()
    } catch {
      setRefreshError(t('officialDashboard.refreshFailed'))
    }
  }

  return (
    <div className="page surveillance-dashboard-page">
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
