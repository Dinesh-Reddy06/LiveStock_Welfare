import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/apiClient'
import { useClaimCase, useVetCases } from '../api/hooks'
import Alert from '../components/Alert'
import { Badge } from '../components/Badge'
import Card from '../components/Card'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import UrgencyBadge from '../components/UrgencyBadge'
import { useAuth } from '../context/AuthContext'
import type { VetCaseListItem } from '../types'
import { STATUS_BADGE_TONE, statusLabel } from '../utils/caseStatus'

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

interface CaseCardProps {
  item: VetCaseListItem
  claimingId: string | null
  onClaim: (caseId: string) => void
}

function CaseCard({ item, claimingId, onClaim }: CaseCardProps) {
  const { t } = useTranslation()
  return (
    <Card>
      <div className="vet-case-card">
        <div className="vet-case-card-top">
          <UrgencyBadge level={item.triage_level} />
          <Badge tone={STATUS_BADGE_TONE[item.status]}>{statusLabel(t, item.status)}</Badge>
        </div>
        <Link to={`/vet/cases/${item.id}`} className="vet-case-card-title">
          {t('vetCaseDetail.caseHeading', { animalType: item.animal_type, count: item.affected_count })}
          {item.death_count > 0 ? t('vetCaseDetail.deathsSuffix', { count: item.death_count }) : ''}
        </Link>
        <p className="vet-case-card-meta">
          <Icon name="user" size={13} /> {item.reporter_full_name}
        </p>
        <p className="vet-case-card-meta">
          <Icon name="mapPin" size={13} /> {item.location.village}, {item.location.district}
          {/* Shown only when both this professional's base and the case have
              a real coordinate. An unknown distance renders as nothing —
              never as a guess or a dash that reads like "far away". */}
          {typeof item.distance_km === 'number' && (
            <span className="vet-case-card-distance">
              {t('vetDashboard.distanceAway', { km: item.distance_km.toFixed(1) })}
            </span>
          )}
        </p>
        <p className="vet-case-card-meta">
          <Icon name="calendar" size={13} /> {formatDate(item.created_at)}
        </p>
        <div className="vet-case-card-actions">
          <Link to={`/vet/cases/${item.id}`} className="button-secondary">
            {t('vetDashboard.reviewCase')}
          </Link>
          {item.status === 'UNDER_REVIEW' && !item.assigned_to_me && (
            <button type="button" onClick={() => onClaim(item.id)} disabled={claimingId === item.id}>
              <Icon name="checkCircle" size={15} />
              {claimingId === item.id ? t('common.claiming') : t('vetDashboard.claimCase')}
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
  const { t } = useTranslation()
  const { profile } = useAuth()
  // The vet's case queue, cached with a 60s freshness window: switching to a
  // case detail page and back is instant, and no longer re-requests the list.
  const { data: cases = [], isPending, isError } = useVetCases()
  const claimCase = useClaimCase()
  const [claimError, setClaimError] = useState<string | null>(null)

  const loading = isPending
  const error = isError ? t('vetDashboard.loadError') : null
  const claimingId = claimCase.isPending ? (claimCase.variables as string) : null

  async function handleClaim(caseId: string) {
    setClaimError(null)
    try {
      // The mutation invalidates the case list on success, so the claimed
      // case moves into "my cases" without this page reloading itself.
      await claimCase.mutateAsync(caseId)
    } catch (err) {
      setClaimError(
        err instanceof ApiError ? String(err.detail ?? err.message) : t('vetDashboard.claimError'),
      )
    }
  }

  const unclaimed = cases.filter((c) => c.status === 'UNDER_REVIEW' && !c.assigned_to_me)
  // req #14: active vs resolved must be separate navigation, driven by the
  // real backend `status` — never a client-side guess.
  const mineActive = cases.filter((c) => c.assigned_to_me && c.status !== 'RESOLVED')
  const mineResolved = cases.filter((c) => c.assigned_to_me && c.status === 'RESOLVED')

  return (
    <div className="page professional-queue-page">
      <PageHeader title={t('vetDashboard.heading')} description={t('vetDashboard.description')} />

      {/* PHASE 1 (item 3): coverage is registered once at signup and shown
          here read-only from `profile` directly — no separate fetch, no
          edit link (see MyProfilePage for the full display). */}
      <p className="section-hint">
        {profile?.primary_district
          ? t('vetDashboard.showingDistrict', {
              district: profile.primary_district,
              villages: profile.service_areas.join(', '),
            })
          : t('vetDashboard.showingEveryDistrict')}
      </p>

      {loading && <p className="loading-text">{t('common.loading')}</p>}
      {error && <Alert variant="error">{error}</Alert>}
      {claimError && <Alert variant="error">{claimError}</Alert>}

      {!loading && !error && cases.length === 0 && (
        <EmptyState
          icon="stethoscope"
          title={t('vetDashboard.emptyTitle')}
          description={t('vetDashboard.emptyDescription')}
        />
      )}

      {unclaimed.length > 0 && (
        <div>
          <h2 className="section-heading">
            <Icon name="alertTriangle" size={17} />
            {t('vetDashboard.unclaimedHeading', { count: unclaimed.length })}
          </h2>
          <div className="vet-case-grid">
            {unclaimed.map((item) => (
              <CaseCard key={item.id} item={item} claimingId={claimingId} onClaim={(id) => void handleClaim(id)} />
            ))}
          </div>
        </div>
      )}

      {mineActive.length > 0 && (
        <div>
          <h2 className="section-heading">
            <Icon name="user" size={17} />
            {t('vetDashboard.myCasesHeading', { count: mineActive.length })}
          </h2>
          <div className="vet-case-grid">
            {mineActive.map((item) => (
              <CaseCard key={item.id} item={item} claimingId={claimingId} onClaim={(id) => void handleClaim(id)} />
            ))}
          </div>
        </div>
      )}

      {mineResolved.length > 0 && (
        <div>
          <h2 className="section-heading">
            <Icon name="checkCircle" size={17} />
            {t('vetDashboard.myResolvedCasesHeading', { count: mineResolved.length })}
          </h2>
          <div className="vet-case-grid">
            {mineResolved.map((item) => (
              <CaseCard key={item.id} item={item} claimingId={claimingId} onClaim={(id) => void handleClaim(id)} />
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
