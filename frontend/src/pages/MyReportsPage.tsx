import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { apiClient } from '../api/apiClient'
import Alert from '../components/Alert'
import { Badge } from '../components/Badge'
import EmptyState from '../components/EmptyState'
import PageHeader from '../components/PageHeader'
import UrgencyBadge from '../components/UrgencyBadge'
import type { HealthReportListItem } from '../types'
import { STATUS_BADGE_TONE, STATUS_LABEL } from '../utils/caseStatus'

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

export default function MyReportsPage() {
  const [reports, setReports] = useState<HealthReportListItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const list = await apiClient.get<HealthReportListItem[]>('/health-reports/me')
        if (!cancelled) setReports(list)
      } catch {
        if (!cancelled) setError('Could not load your reports. Please check your connection and try again.')
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <div className="page">
      <PageHeader
        title="My reports"
        description="Every health report you've submitted, and the status of any veterinary assistance requested."
        actionTo="/report"
        actionLabel="New report"
        actionIcon="plus"
      />

      {loading && <p className="loading-text">Loading…</p>}
      {error && <Alert variant="error">{error}</Alert>}

      {!loading && !error && reports.length === 0 && (
        <EmptyState
          icon="report"
          title="No reports yet"
          description="Report a health issue in your animals to get an instant triage result."
          actionTo="/report"
          actionLabel="Report a health issue"
        />
      )}

      {reports.length > 0 && (
        <div className="case-list">
          {reports.map((report) => (
            <Link key={report.id} to={`/reports/${report.id}`} className="case-list-item">
              <div className="case-list-item-main">
                <div className="case-list-item-top">
                  <UrgencyBadge level={report.triage_level} />
                  <Badge tone={STATUS_BADGE_TONE[report.status]}>{STATUS_LABEL[report.status]}</Badge>
                </div>
                <p className="case-list-item-title">
                  {report.animal_type} — {report.affected_count} affected
                  {report.death_count > 0 ? `, ${report.death_count} death(s)` : ''}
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
