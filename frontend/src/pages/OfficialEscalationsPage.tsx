import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiClient } from '../api/apiClient'
import Alert from '../components/Alert'
import EmptyState from '../components/EmptyState'
import EscalationCard from '../components/EscalationCard'
import PageHeader from '../components/PageHeader'
import type { CaseEscalationListItem, EscalationStatus } from '../types'

const STATUS_FILTERS: { value: EscalationStatus | 'ALL'; labelKey: string }[] = [
  { value: 'OPEN', labelKey: 'escalationStatus.OPEN' },
  { value: 'ACKNOWLEDGED', labelKey: 'escalationStatus.ACKNOWLEDGED' },
  { value: 'RESOLVED', labelKey: 'escalationStatus.RESOLVED' },
  { value: 'ALL', labelKey: 'officialAlerts.filterAll' },
]

/**
 * MAJOR PHASE 1, section G — an official's single-case escalation queue: a
 * vet who has claimed a case can flag it for official attention (see
 * DiagnosticsEscalationCard on the vet's case view); this is where an
 * official reviews and acts on that queue. Deliberately separate from the
 * population-level early-warning alerts queue (OfficialAlertsPage) — an
 * escalation is never auto-converted into a surveillance alert, and this
 * queue never shows a farmer's identity (see CaseEscalationListItem).
 * Defaults to "Open" — that's the queue an official actually needs to work
 * through day to day, same reasoning as VetDashboardPage's default filter.
 */
export default function OfficialEscalationsPage() {
  const { t } = useTranslation()
  const [statusFilter, setStatusFilter] = useState<EscalationStatus | 'ALL'>('OPEN')
  const [escalations, setEscalations] = useState<CaseEscalationListItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(
    async (status: EscalationStatus | 'ALL') => {
      setLoading(true)
      setError(null)
      try {
        const query = status === 'ALL' ? '' : `?status=${status}`
        const list = await apiClient.get<CaseEscalationListItem[]>(`/official/escalations${query}`)
        setEscalations(list)
      } catch {
        setError(t('officialEscalations.loadError'))
      } finally {
        setLoading(false)
      }
    },
    [t],
  )

  useEffect(() => {
    void load(statusFilter)
  }, [load, statusFilter])

  return (
    <div className="page">
      <PageHeader title={t('officialEscalations.heading')} description={t('officialEscalations.description')} />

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

      {!loading && !error && escalations.length === 0 && (
        <EmptyState
          icon="alertTriangle"
          title={t('officialEscalations.emptyTitle')}
          description={t('officialEscalations.emptyDescription')}
        />
      )}

      {escalations.length > 0 && (
        <div className="alert-grid">
          {escalations.map((escalation) => (
            <EscalationCard key={escalation.id} escalation={escalation} />
          ))}
        </div>
      )}
    </div>
  )
}
