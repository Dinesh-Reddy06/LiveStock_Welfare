import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import { Badge } from '../components/Badge'
import Card from '../components/Card'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import UrgencyBadge from '../components/UrgencyBadge'
import type { HealthReportDetail, VetCaseListItem } from '../types'
import { STATUS_BADGE_TONE, STATUS_LABEL } from '../utils/caseStatus'

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

interface CaseCardProps {
  item: VetCaseListItem
  claimingId: string | null
  onClaim: (caseId: string) => void
}

function CaseCard({ item, claimingId, onClaim }: CaseCardProps) {
  return (
    <Card>
      <div className="vet-case-card">
        <div className="vet-case-card-top">
          <UrgencyBadge level={item.triage_level} />
          <Badge tone={STATUS_BADGE_TONE[item.status]}>{STATUS_LABEL[item.status]}</Badge>
        </div>
        <Link to={`/vet/cases/${item.id}`} className="vet-case-card-title">
          {item.animal_type} — {item.affected_count} affected
          {item.death_count > 0 ? `, ${item.death_count} death(s)` : ''}
        </Link>
        <p className="vet-case-card-meta">
          <Icon name="user" size={13} /> {item.reporter_full_name}
        </p>
        <p className="vet-case-card-meta">
          <Icon name="mapPin" size={13} /> {item.location.village}, {item.location.district}
        </p>
        <p className="vet-case-card-meta">
          <Icon name="calendar" size={13} /> {formatDate(item.created_at)}
        </p>
        <div className="vet-case-card-actions">
          <Link to={`/vet/cases/${item.id}`} className="button-secondary">
            Review case
          </Link>
          {item.status === 'UNDER_REVIEW' && !item.assigned_to_me && (
            <button type="button" onClick={() => onClaim(item.id)} disabled={claimingId === item.id}>
              <Icon name="checkCircle" size={15} />
              {claimingId === item.id ? 'Claiming…' : 'Claim case'}
            </button>
          )}
        </div>
      </div>
    </Card>
  )
}

/** Veterinarian's case queue: every unclaimed assistance request plus every
 * case this vet has personally claimed, prioritized by triage severity —
 * a dedicated view, deliberately distinct from the farmer dashboard. */
export default function VetDashboardPage() {
  const [cases, setCases] = useState<VetCaseListItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [claimingId, setClaimingId] = useState<string | null>(null)
  const [claimError, setClaimError] = useState<string | null>(null)

  async function load() {
    setError(null)
    try {
      const list = await apiClient.get<VetCaseListItem[]>('/vet/cases')
      setCases(list)
    } catch {
      setError('Could not load cases. Please check your connection and try again.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  async function handleClaim(caseId: string) {
    setClaimError(null)
    setClaimingId(caseId)
    try {
      await apiClient.post<HealthReportDetail>(`/vet/cases/${caseId}/claim`, {})
      await load()
    } catch (err) {
      setClaimError(
        err instanceof ApiError
          ? String(err.detail ?? err.message)
          : 'Could not claim this case — it may have just been claimed by another veterinarian.',
      )
    } finally {
      setClaimingId(null)
    }
  }

  const unclaimed = cases.filter((c) => c.status === 'UNDER_REVIEW' && !c.assigned_to_me)
  const mine = cases.filter((c) => c.assigned_to_me)

  return (
    <div className="page">
      <PageHeader
        title="Veterinary cases"
        description="Assistance requests from farmers, prioritized by triage severity."
      />

      {loading && <p className="loading-text">Loading…</p>}
      {error && <Alert variant="error">{error}</Alert>}
      {claimError && <Alert variant="error">{claimError}</Alert>}

      {!loading && !error && cases.length === 0 && (
        <EmptyState
          icon="stethoscope"
          title="No cases right now"
          description="New assistance requests from farmers will appear here, prioritized by severity."
        />
      )}

      {unclaimed.length > 0 && (
        <div>
          <h2 className="section-heading">
            <Icon name="alertTriangle" size={17} />
            Unclaimed requests ({unclaimed.length})
          </h2>
          <div className="vet-case-grid">
            {unclaimed.map((item) => (
              <CaseCard key={item.id} item={item} claimingId={claimingId} onClaim={(id) => void handleClaim(id)} />
            ))}
          </div>
        </div>
      )}

      {mine.length > 0 && (
        <div>
          <h2 className="section-heading">
            <Icon name="user" size={17} />
            My cases ({mine.length})
          </h2>
          <div className="vet-case-grid">
            {mine.map((item) => (
              <CaseCard key={item.id} item={item} claimingId={claimingId} onClaim={(id) => void handleClaim(id)} />
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
