import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient } from '../api/apiClient'
import Alert from '../components/Alert'
import { Badge } from '../components/Badge'
import Card from '../components/Card'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import UrgencyBadge from '../components/UrgencyBadge'
import type { DistrictAssignment, VetCaseListItem } from '../types'
import { STATUS_BADGE_TONE, statusLabel } from '../utils/caseStatus'

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

function CaseCard({ item }: { item: VetCaseListItem }) {
  const { t } = useTranslation()
  return (
    <Card>
      <div className="vet-case-card">
        <div className="vet-case-card-top">
          <UrgencyBadge level={item.triage_level} />
          <Badge tone={STATUS_BADGE_TONE[item.status]}>{statusLabel(t, item.status)}</Badge>
        </div>
        <Link to={`/para-vet/cases/${item.id}`} className="vet-case-card-title">
          {t('vetCaseDetail.caseHeading', { animalType: item.animal_type, count: item.affected_count })}
          {item.death_count > 0 ? t('vetCaseDetail.deathsSuffix', { count: item.death_count }) : ''}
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
          <Link to={`/para-vet/cases/${item.id}`} className="button-secondary">
            {t('paraVetDashboard.reviewCase')}
          </Link>
        </div>
      </div>
    </Card>
  )
}

/** MAJOR PHASE 1, section A: a para-veterinary worker's case support queue
 * — every case that has had veterinary assistance requested, within their
 * configured districts. Deliberately does not offer a "claim" action (that
 * remains veterinarian-only — see para_vet_service.py) — a para-vet reviews
 * a case and adds field-visit notes, not claim/resolve decisions. */
export default function ParaVetDashboardPage() {
  const { t } = useTranslation()
  const [cases, setCases] = useState<VetCaseListItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [myDistricts, setMyDistricts] = useState<string[] | null>(null)

  useEffect(() => {
    apiClient
      .get<VetCaseListItem[]>('/para-vet/cases')
      .then(setCases)
      .catch(() => setError(t('paraVetDashboard.loadError')))
      .finally(() => setLoading(false))
    apiClient
      .get<DistrictAssignment>('/para-vet/service-areas')
      .then((assignment) => setMyDistricts(assignment.districts))
      .catch(() => setMyDistricts(null))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const activeCases = cases.filter((c) => c.status !== 'RESOLVED')
  const resolvedCases = cases.filter((c) => c.status === 'RESOLVED')

  return (
    <div className="page">
      <PageHeader title={t('paraVetDashboard.heading')} description={t('paraVetDashboard.description')} />

      {myDistricts && (
        <p className="section-hint">
          {myDistricts.length === 0
            ? t('paraVetDashboard.showingEveryDistrict')
            : t('paraVetDashboard.showingDistricts', { districts: myDistricts.join(', ') })}{' '}
          <Link to="/profile">{t('paraVetDashboard.editServiceAreas')}</Link>
        </p>
      )}

      {loading && <p className="loading-text">{t('common.loading')}</p>}
      {error && <Alert variant="error">{error}</Alert>}

      {!loading && !error && cases.length === 0 && (
        <EmptyState
          icon="stethoscope"
          title={t('paraVetDashboard.emptyTitle')}
          description={t('paraVetDashboard.emptyDescription')}
        />
      )}

      {/* req #14 (applies to para-vets too): active vs resolved must be
          separate navigation, driven by the real backend `status`. */}
      {activeCases.length > 0 && (
        <div>
          <h2 className="section-heading">
            <Icon name="alertTriangle" size={17} />
            {t('paraVetDashboard.activeCasesHeading', { count: activeCases.length })}
          </h2>
          <div className="vet-case-grid">
            {activeCases.map((item) => (
              <CaseCard key={item.id} item={item} />
            ))}
          </div>
        </div>
      )}

      {resolvedCases.length > 0 && (
        <div>
          <h2 className="section-heading">
            <Icon name="checkCircle" size={17} />
            {t('paraVetDashboard.resolvedCasesHeading', { count: resolvedCases.length })}
          </h2>
          <div className="vet-case-grid">
            {resolvedCases.map((item) => (
              <CaseCard key={item.id} item={item} />
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
