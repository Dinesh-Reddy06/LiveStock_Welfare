import { type FormEvent, useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import { AnimalTypeBadge, Badge } from '../components/Badge'
import Card from '../components/Card'
import CaseTimeline from '../components/CaseTimeline'
import DiagnosticsEscalationCard from '../components/DiagnosticsEscalationCard'
import EnvironmentalContextCard from '../components/EnvironmentalContextCard'
import Icon from '../components/Icon'
import MediaGallery from '../components/MediaGallery'
import UrgencyBadge from '../components/UrgencyBadge'
import type { FieldVisitNoteInput, HealthReportDetail } from '../types'
import { STATUS_BADGE_TONE, statusLabel } from '../utils/caseStatus'
import { symptomLabel } from '../utils/symptomLabels'

/** A para-veterinary worker's read/support view of a single case (MAJOR
 * PHASE 1, section A): the same shared GET /health-reports/{id} data as the
 * farmer's and veterinarian's own views (field-level access decided
 * server-side — see health_report_service._can_view's PARA_VET branch), but
 * with a dedicated action a vet/farmer view doesn't have — adding a
 * field-visit note — and none of the veterinarian-only actions (claim,
 * resolve, request diagnostics, escalate). Diagnostics/escalation are still
 * shown here, read-only, for the "one connected system" transparency the
 * brief asks for. */
export default function ParaVetCaseDetailPage() {
  const { t } = useTranslation()
  const { reportId } = useParams<{ reportId: string }>()

  const [detail, setDetail] = useState<HealthReportDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [note, setNote] = useState('')
  const [submittingNote, setSubmittingNote] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  // req #12: structured field-visit intervention fields — a real Yes/No
  // record of what was actually done on this visit, never a free-text
  // stand-in for a diagnosis (only a vet's own case actions do that).
  const [vaccinationGiven, setVaccinationGiven] = useState(false)
  const [vaccineName, setVaccineName] = useState('')
  const [vaccinationDate, setVaccinationDate] = useState('')
  const [vaccinationNotes, setVaccinationNotes] = useState('')
  const [firstAidGiven, setFirstAidGiven] = useState(false)
  const [firstAidDetails, setFirstAidDetails] = useState('')
  const [firstAidDate, setFirstAidDate] = useState('')
  // PHASE 1 (item 9): third structured intervention category.
  const [otherTreatmentGiven, setOtherTreatmentGiven] = useState(false)
  const [otherTreatmentDetails, setOtherTreatmentDetails] = useState('')
  const [otherTreatmentDate, setOtherTreatmentDate] = useState('')

  const load = useCallback(async (cancelled?: () => boolean) => {
    if (!reportId) return
    try {
      const loaded = await apiClient.get<HealthReportDetail>(`/health-reports/${reportId}`)
      if (cancelled?.()) return
      setDetail(loaded)
      setError(null)
    } catch {
      if (cancelled?.()) return
      setError(t('paraVetCaseDetail.loadError'))
    } finally {
      if (!cancelled?.()) setLoading(false)
    }
  }, [reportId, t])

  useEffect(() => {
    // PHASE 1 fix (item 2, "missing loading cleanup").
    let cancelled = false
    void load(() => cancelled)
    return () => {
      cancelled = true
    }
  }, [load])

  async function handleAddNote(e: FormEvent) {
    e.preventDefault()
    if (!reportId || !note.trim()) return
    setActionError(null)
    if (vaccinationGiven && !vaccineName.trim()) {
      setActionError(t('paraVetCaseDetail.vaccineNameRequired'))
      return
    }
    if (firstAidGiven && !firstAidDetails.trim()) {
      setActionError(t('paraVetCaseDetail.firstAidDetailsRequired'))
      return
    }
    if (otherTreatmentGiven && !otherTreatmentDetails.trim()) {
      setActionError(t('paraVetCaseDetail.otherTreatmentDetailsRequired'))
      return
    }
    setSubmittingNote(true)
    try {
      const payload: FieldVisitNoteInput = {
        notes: note.trim(),
        vaccination_given: vaccinationGiven,
        vaccine_name: vaccinationGiven ? vaccineName.trim() : null,
        vaccination_date: vaccinationGiven ? vaccinationDate || null : null,
        vaccination_notes: vaccinationGiven ? vaccinationNotes.trim() || null : null,
        first_aid_given: firstAidGiven,
        first_aid_details: firstAidGiven ? firstAidDetails.trim() : null,
        first_aid_date: firstAidGiven ? firstAidDate || null : null,
        other_treatment_given: otherTreatmentGiven,
        other_treatment_details: otherTreatmentGiven ? otherTreatmentDetails.trim() : null,
        other_treatment_date: otherTreatmentGiven ? otherTreatmentDate || null : null,
      }
      const updated = await apiClient.post<HealthReportDetail>(`/para-vet/cases/${reportId}/field-visit`, payload)
      setDetail(updated)
      setNote('')
      setVaccinationGiven(false)
      setVaccineName('')
      setVaccinationDate('')
      setVaccinationNotes('')
      setFirstAidGiven(false)
      setFirstAidDetails('')
      setFirstAidDate('')
      setOtherTreatmentGiven(false)
      setOtherTreatmentDetails('')
      setOtherTreatmentDate('')
    } catch (err) {
      setActionError(err instanceof ApiError ? String(err.detail ?? err.message) : t('paraVetCaseDetail.saveNoteFailed'))
    } finally {
      setSubmittingNote(false)
    }
  }

  if (loading) return <p className="loading-text">{t('common.loading')}</p>
  if (error || !detail) return <Alert variant="error">{error ?? t('paraVetCaseDetail.notFound')}</Alert>

  const historyHref = detail.animal
    ? `/animals/${detail.animal.id}/history`
    : detail.herd
      ? `/herds/${detail.herd.id}/history`
      : null

  return (
    <div className="page page-narrow">
      <div>
        <Link to="/para-vet/cases" className="icon-link">
          <Icon name="arrowLeft" size={14} />
          {t('paraVetCaseDetail.backToCases')}
        </Link>
        <h1 style={{ marginTop: '0.6rem' }}>
          {t('vetCaseDetail.caseHeading', { animalType: detail.animal_type, count: detail.affected_count })}
          {detail.death_count > 0 ? t('vetCaseDetail.deathsSuffix', { count: detail.death_count }) : ''}
        </h1>
        <div className="severity-card-top" style={{ marginTop: '0.4rem' }}>
          <UrgencyBadge level={detail.triage.triage_level} size="lg" />
          <Badge tone={STATUS_BADGE_TONE[detail.status]}>{statusLabel(t, detail.status)}</Badge>
        </div>
      </div>

      <Card>
        <h2 className="section-heading">
          <Icon name="user" size={17} />
          {t('paraVetCaseDetail.reporterHeading')}
        </h2>
        <p>{detail.reporter.full_name}</p>
        <p className="section-hint">
          <Icon name="mapPin" size={13} /> {detail.location.village}, {detail.location.block ? `${detail.location.block}, ` : ''}
          {detail.location.district}, {detail.location.state}
        </p>
      </Card>

      {(detail.animal || detail.herd) && (
        <Card>
          <h2 className="section-heading">
            <Icon name="animal" size={17} />
            {detail.animal ? t('paraVetCaseDetail.animalRecordHeading') : t('paraVetCaseDetail.herdRecordHeading')}
          </h2>
          {detail.animal && (
            <p>
              {detail.animal.name_or_tag || t('common.unnamed')} <AnimalTypeBadge type={detail.animal.animal_type} />
            </p>
          )}
          {detail.herd && (
            <p>
              {detail.herd.herd_name || t('paraVetCaseDetail.unnamedHerd')} <AnimalTypeBadge type={detail.herd.animal_type} /> —{' '}
              {t('paraVetCaseDetail.totalAnimals', { count: detail.herd.total_count })}
            </p>
          )}
          {historyHref && (
            <Link to={historyHref} className="icon-link">
              <Icon name="activity" size={14} />
              {t('paraVetCaseDetail.viewHistoryAndRecord')}
            </Link>
          )}
        </Card>
      )}

      <Card>
        <h2 className="section-heading">
          <Icon name="activity" size={17} />
          {t('paraVetCaseDetail.evaluationHeading')}
        </h2>
        <p className="section-hint">
          {t('paraVetCaseDetail.symptomsReported', {
            symptoms:
              detail.symptoms.length > 0
                ? detail.symptoms.map((code) => symptomLabel(t, code)).join(', ')
                : t('paraVetCaseDetail.noSymptomsRecorded'),
          })}
        </p>
        {detail.condition_trend && (
          <p className="section-hint">{t('paraVetCaseDetail.conditionTrendLabel', { trend: detail.condition_trend })}</p>
        )}
        {detail.description && <p>{detail.description}</p>}
      </Card>

      <EnvironmentalContextCard endpoint={`/health-reports/${detail.id}/weather`} />

      <Card>
        <h2 className="section-heading">
          <Icon name="camera" size={17} />
          {t('paraVetCaseDetail.photosHeading')}
        </h2>
        <MediaGallery media={detail.media} />
      </Card>

      <DiagnosticsEscalationCard report={detail} canManage={false} onUpdate={setDetail} />

      <Card>
        <h2 className="section-heading">
          <Icon name="edit" size={17} />
          {t('paraVetCaseDetail.addNoteHeading')}
        </h2>
        <p className="section-hint">{t('paraVetCaseDetail.addNoteHint')}</p>
        <form onSubmit={(e) => void handleAddNote(e)} className="form">
          <label>
            {t('paraVetCaseDetail.visitNotesLabel')}
            <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} required />
          </label>

          <div className="form-section-divider">
            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={vaccinationGiven}
                onChange={(e) => setVaccinationGiven(e.target.checked)}
              />
              {t('paraVetCaseDetail.vaccinationGiven')}
            </label>
            {vaccinationGiven && (
              <div className="form-row">
                <label>
                  {t('paraVetCaseDetail.vaccineNameLabel')}
                  <input value={vaccineName} onChange={(e) => setVaccineName(e.target.value)} required />
                </label>
                <label>
                  {t('paraVetCaseDetail.vaccinationDateLabel')}
                  <input type="date" value={vaccinationDate} onChange={(e) => setVaccinationDate(e.target.value)} />
                </label>
              </div>
            )}
            {vaccinationGiven && (
              <label>
                {t('paraVetCaseDetail.vaccinationNotesLabel')}
                <textarea
                  value={vaccinationNotes}
                  onChange={(e) => setVaccinationNotes(e.target.value)}
                  rows={2}
                />
              </label>
            )}
          </div>

          <div className="form-section-divider">
            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={firstAidGiven}
                onChange={(e) => setFirstAidGiven(e.target.checked)}
              />
              {t('paraVetCaseDetail.firstAidGiven')}
            </label>
            {firstAidGiven && (
              <div className="form-row">
                <label>
                  {t('paraVetCaseDetail.firstAidDetailsLabel')}
                  <input value={firstAidDetails} onChange={(e) => setFirstAidDetails(e.target.value)} required />
                </label>
                <label>
                  {t('paraVetCaseDetail.firstAidDateLabel')}
                  <input type="date" value={firstAidDate} onChange={(e) => setFirstAidDate(e.target.value)} />
                </label>
              </div>
            )}
          </div>

          {/* PHASE 1 (item 9): third structured intervention category,
              independent of vaccination/first-aid above. */}
          <div className="form-section-divider">
            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={otherTreatmentGiven}
                onChange={(e) => setOtherTreatmentGiven(e.target.checked)}
              />
              {t('paraVetCaseDetail.otherTreatmentGiven')}
            </label>
            {otherTreatmentGiven && (
              <div className="form-row">
                <label>
                  {t('paraVetCaseDetail.otherTreatmentDetailsLabel')}
                  <input
                    value={otherTreatmentDetails}
                    onChange={(e) => setOtherTreatmentDetails(e.target.value)}
                    required
                  />
                </label>
                <label>
                  {t('paraVetCaseDetail.otherTreatmentDateLabel')}
                  <input
                    type="date"
                    value={otherTreatmentDate}
                    onChange={(e) => setOtherTreatmentDate(e.target.value)}
                  />
                </label>
              </div>
            )}
          </div>

          <div className="form-actions">
            <button type="submit" disabled={submittingNote || !note.trim()}>
              <Icon name="checkCircle" size={16} />
              {submittingNote ? t('common.saving') : t('paraVetCaseDetail.saveNote')}
            </button>
          </div>
        </form>
        {actionError && <Alert variant="error">{actionError}</Alert>}
      </Card>

      <Card>
        <h2 className="section-heading">
          <Icon name="clock" size={17} />
          {t('paraVetCaseDetail.caseActivityHeading')}
        </h2>
        <CaseTimeline updates={detail.case_updates} />
      </Card>
    </div>
  )
}
