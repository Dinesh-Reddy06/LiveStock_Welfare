import { type FormEvent, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/apiClient'
import { useAddHealthRecord, useAnimalHistory, useHerdHistory } from '../api/hooks'
import Alert from '../components/Alert'
import { AnimalTypeBadge, Badge } from '../components/Badge'
import Card from '../components/Card'
import Icon from '../components/Icon'
import { useAuth } from '../context/AuthContext'
import type { HistoryEvent, TreatmentInput, VaccinationInput } from '../types'
import { HISTORY_EVENT_TONE, historyEventLabel } from '../utils/recordStatus'
import { roleHomePath } from '../utils/roleHome'
import type { TFunction } from 'i18next'

interface HistoryPageProps {
  kind: 'animal' | 'herd'
}

function formatWhen(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

// A vet/para-vet reviewing a case links here to see prior context and to
// record a vaccination/treatment (MAJOR PHASE 1, sections B/C/D) — the same
// case detail this event's related_report_id points back to, but the exact
// route differs per role (each has its own dedicated case-detail page).
function caseLinkFor(role: string | undefined, reportId: string): string {
  if (role === 'VETERINARIAN') return `/vet/cases/${reportId}`
  if (role === 'PARA_VET') return `/para-vet/cases/${reportId}`
  return `/reports/${reportId}`
}

function EventRow({ event, caseHref, t }: { event: HistoryEvent; caseHref: string | null; t: TFunction }) {
  return (
    <li className="record-list-item history-timeline-item">
      <div className="record-list-item-top">
        <strong>{event.title}</strong>
        <Badge tone={HISTORY_EVENT_TONE[event.event_type]}>{historyEventLabel(t, event.event_type)}</Badge>
      </div>
      {event.description && <p>{event.description}</p>}
      {event.status && <p className="section-hint">{t('history.statusLabel', { status: event.status })}</p>}
      {event.recorded_by_name && <p className="section-hint">{t('history.recordedBy', { name: event.recorded_by_name })}</p>}
      <p className="case-timeline-when">{formatWhen(event.occurred_at)}</p>
      {caseHref && (
        <Link to={caseHref} className="icon-link">
          <Icon name="chevronRight" size={13} />
          {t('history.viewCase')}
        </Link>
      )}
    </li>
  )
}

/** Unified animal/herd health-history timeline (MAJOR PHASE 1, section B):
 * health reports, vaccinations, treatments, and diagnostic referrals for one
 * animal or herd, newest first. A farmer sees their own animals'/herds'
 * history read-only; a veterinarian or para-vet may look up any animal/herd
 * (professional access — see animal_service.get_animal_for_viewer) and may
 * also record a new vaccination or treatment directly from this page
 * (sections C/D), since this is the one place that already shows what's
 * been done so far. */
export default function HistoryPage({ kind }: HistoryPageProps) {
  const { t } = useTranslation()
  const { animalId, herdId } = useParams<{ animalId?: string; herdId?: string }>()
  const recordId = kind === 'animal' ? animalId : herdId
  const { profile } = useAuth()
  const canRecord = profile?.role === 'VETERINARIAN' || profile?.role === 'PARA_VET'

  // One hook per kind, only one of which is ever enabled — both are cached
  // per record id, so returning to a timeline you already opened is instant.
  const animalHistory = useAnimalHistory(kind === 'animal' ? recordId : undefined)
  const herdHistory = useHerdHistory(kind === 'herd' ? recordId : undefined)
  const active = kind === 'animal' ? animalHistory : herdHistory

  const history = active.data
  const loading = active.isPending
  const error = active.isError ? t('history.loadError', { kind }) : null

  // Recording a vaccination or a treatment both refresh this same timeline.
  const addVaccination = useAddHealthRecord('vaccinations')
  const addTreatment = useAddHealthRecord('treatments')

  const [activeTab, setActiveTab] = useState<'vaccination' | 'treatment'>('vaccination')
  const [vaccineName, setVaccineName] = useState('')
  const [vaccinationDate, setVaccinationDate] = useState('')
  const [nextDueDate, setNextDueDate] = useState('')
  const [vaccinationNotes, setVaccinationNotes] = useState('')

  const [treatmentDescription, setTreatmentDescription] = useState('')
  const [treatmentDate, setTreatmentDate] = useState('')
  const [relatedReportId, setRelatedReportId] = useState('')
  const [treatmentNotes, setTreatmentNotes] = useState('')

  const [formError, setFormError] = useState<string | null>(null)
  const [savedMessage, setSavedMessage] = useState<string | null>(null)
  const submitting = addVaccination.isPending || addTreatment.isPending

  async function handleAddVaccination(e: FormEvent) {
    e.preventDefault()
    if (!recordId || !vaccineName.trim() || !vaccinationDate) return
    setFormError(null)
    setSavedMessage(null)
    try {
      const association = kind === 'animal' ? { animal_id: recordId } : { herd_id: recordId }
      const payload: VaccinationInput = {
        ...association,
        vaccine_name: vaccineName.trim(),
        vaccination_date: vaccinationDate,
        next_due_date: nextDueDate || null,
        notes: vaccinationNotes.trim() || null,
      }
      // Invalidates the animal/herd caches, so the timeline below refreshes
      // itself — no manual reload call.
      await addVaccination.mutateAsync(payload)
      setVaccineName('')
      setVaccinationDate('')
      setNextDueDate('')
      setVaccinationNotes('')
      setSavedMessage(t('history.vaccinationSaved'))
    } catch (err) {
      setFormError(
        err instanceof ApiError ? String(err.detail ?? err.message) : t('history.vaccinationSaveFailed'),
      )
    }
  }

  async function handleAddTreatment(e: FormEvent) {
    e.preventDefault()
    if (!recordId || !treatmentDescription.trim() || !treatmentDate) return
    setFormError(null)
    setSavedMessage(null)
    try {
      const association = kind === 'animal' ? { animal_id: recordId } : { herd_id: recordId }
      const payload: TreatmentInput = {
        ...association,
        related_report_id: relatedReportId || null,
        treatment_date: treatmentDate,
        treatment_description: treatmentDescription.trim(),
        notes: treatmentNotes.trim() || null,
      }
      await addTreatment.mutateAsync(payload)
      setTreatmentDescription('')
      setTreatmentDate('')
      setRelatedReportId('')
      setTreatmentNotes('')
      setSavedMessage(t('history.treatmentSaved'))
    } catch (err) {
      setFormError(
        err instanceof ApiError ? String(err.detail ?? err.message) : t('history.treatmentSaveFailed'),
      )
    }
  }

  if (loading) return <p className="loading-text">{t('common.loading')}</p>
  if (error || !history) return <Alert variant="error">{error ?? t('history.notFound')}</Alert>

  // `history` is AnimalHistory | HerdHistory (one hook per kind, only one
  // ever enabled — see above). Narrow on the property that actually
  // distinguishes the two rather than asserting: if either response shape
  // ever changes, this becomes a compile error instead of a runtime
  // `undefined`. `subject` is Animal | Herd, and both carry `animal_type`.
  const subject = 'animal' in history ? history.animal : history.herd
  const reportEvents = history.events.filter((e) => e.event_type === 'HEALTH_REPORT')
  const backTo = kind === 'animal' ? '/animals' : '/herds'

  return (
    <div className="page page-detail">
      <div>
        <Link to={canRecord ? roleHomePath(profile?.role) : backTo} className="icon-link">
          <Icon name="arrowLeft" size={14} />
          {t('common.back')}
        </Link>
        <h1 style={{ marginTop: '0.6rem' }}>
          {'animal' in history
            ? history.animal.name_or_tag || t('history.unnamedAnimal')
            : history.herd.herd_name || t('history.unnamedHerd')}
          {t('history.healthHistorySuffix')}
        </h1>
        <p className="page-header-description">
          <AnimalTypeBadge type={subject.animal_type} />
          {'herd' in history && t('history.animalsCount', { count: history.herd.total_count })}
        </p>
      </div>

      <Card>
        <h2 className="section-heading">
          <Icon name="activity" size={17} />
          {t('history.timelineHeading')}
        </h2>
        {history.events.length === 0 ? (
          <p className="section-hint">{t('history.noEvents')}</p>
        ) : (
          <ul className="record-list">
            {history.events.map((event) => (
              <EventRow
                key={`${event.event_type}-${event.id}`}
                event={event}
                caseHref={event.related_report_id ? caseLinkFor(profile?.role, event.related_report_id) : null}
                t={t}
              />
            ))}
          </ul>
        )}
      </Card>

      {canRecord && (
        <Card>
          <h2 className="section-heading">
            <Icon name="syringe" size={17} />
            {t('history.recordHeading')}
          </h2>
          <p className="section-hint">{t('history.recordHint')}</p>

          <div className="history-form-tabs" role="tablist" aria-label="Record type">
            <button
              type="button"
              className={activeTab === 'vaccination' ? '' : 'button-secondary'}
              onClick={() => setActiveTab('vaccination')}
              aria-pressed={activeTab === 'vaccination'}
            >
              <Icon name="syringe" size={15} />
              {t('history.vaccinationTab')}
            </button>
            <button
              type="button"
              className={activeTab === 'treatment' ? '' : 'button-secondary'}
              onClick={() => setActiveTab('treatment')}
              aria-pressed={activeTab === 'treatment'}
            >
              <Icon name="stethoscope" size={15} />
              {t('history.treatmentTab')}
            </button>
          </div>

          {activeTab === 'vaccination' ? (
            <form onSubmit={(e) => void handleAddVaccination(e)} className="form">
              <label>
                {t('history.vaccineName')}
                <input value={vaccineName} onChange={(e) => setVaccineName(e.target.value)} required />
              </label>
              <div className="form-row">
                <label>
                  {t('history.dateAdministered')}
                  <input
                    type="date"
                    value={vaccinationDate}
                    onChange={(e) => setVaccinationDate(e.target.value)}
                    required
                  />
                </label>
                <label>
                  {t('history.nextDueDate')}
                  <input type="date" value={nextDueDate} onChange={(e) => setNextDueDate(e.target.value)} />
                </label>
              </div>
              <label>
                {t('history.notesOptional')}
                <textarea value={vaccinationNotes} onChange={(e) => setVaccinationNotes(e.target.value)} rows={2} />
              </label>
              <div className="form-actions">
                <button type="submit" disabled={submitting}>
                  <Icon name="syringe" size={16} />
                  {submitting ? t('common.saving') : t('history.recordVaccination')}
                </button>
              </div>
            </form>
          ) : (
            <form onSubmit={(e) => void handleAddTreatment(e)} className="form">
              <label>
                {t('history.treatmentDescription')}
                <input
                  value={treatmentDescription}
                  onChange={(e) => setTreatmentDescription(e.target.value)}
                  placeholder={t('history.treatmentDescriptionPlaceholder')}
                  required
                />
              </label>
              <label>
                {t('history.treatmentDate')}
                <input type="date" value={treatmentDate} onChange={(e) => setTreatmentDate(e.target.value)} required />
              </label>
              {reportEvents.length > 0 && (
                <label>
                  {t('history.relatedReportOptional')}
                  <select value={relatedReportId} onChange={(e) => setRelatedReportId(e.target.value)}>
                    <option value="">{t('history.notLinkedToReport')}</option>
                    {reportEvents.map((event) => (
                      <option key={event.id} value={event.related_report_id ?? event.id}>
                        {event.title} — {formatWhen(event.occurred_at)}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label>
                {t('history.notesOptional')}
                <textarea value={treatmentNotes} onChange={(e) => setTreatmentNotes(e.target.value)} rows={2} />
              </label>
              <div className="form-actions">
                <button type="submit" disabled={submitting}>
                  <Icon name="stethoscope" size={16} />
                  {submitting ? t('common.saving') : t('history.recordTreatment')}
                </button>
              </div>
            </form>
          )}

          {formError && <Alert variant="error">{formError}</Alert>}
          {savedMessage && <Alert variant="success">{savedMessage}</Alert>}
        </Card>
      )}
    </div>
  )
}
