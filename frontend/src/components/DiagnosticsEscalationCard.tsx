import { type FormEvent, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import type {
  DiagnosticReferral,
  Facility,
  HealthReportDetail,
} from '../types'
import {
  ESCALATION_STATUS_TONE,
  REFERRAL_NEXT_STATUS,
  REFERRAL_STATUS_TONE,
  escalationStatusLabel,
  facilityTypeLabel,
  referralStatusLabel,
} from '../utils/recordStatus'
import Alert from './Alert'
import { Badge } from './Badge'
import Card from './Card'
import Icon from './Icon'

interface DiagnosticsEscalationCardProps {
  report: HealthReportDetail
  // Only the vet who has actually claimed this case can request/advance a
  // referral or escalate — same rule the backend enforces (see
  // diagnostic_service.py / escalation_service.py docstrings). Everyone
  // else (the reporting farmer, an authorized para-vet) sees this section
  // read-only, which is also all the backend would accept from them.
  canManage: boolean
  onUpdate: (updated: HealthReportDetail) => void
}

function formatWhen(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
}

/** MAJOR PHASE 1, sections F & G: sample collection / lab referral
 * lifecycle and case escalation — shared by the farmer's own report view,
 * the vet's case review, and a para-vet's case view. Never claims real
 * laboratory integration exists — this is a coordination/record-keeping
 * view over `diagnostic_referrals` / `case_escalations`. */
export default function DiagnosticsEscalationCard({ report, canManage, onUpdate }: DiagnosticsEscalationCardProps) {
  const { t } = useTranslation()
  const [facilities, setFacilities] = useState<Facility[]>([])
  const [facilitiesError, setFacilitiesError] = useState<string | null>(null)

  const [facilityId, setFacilityId] = useState('')
  const [sampleType, setSampleType] = useState('')
  const [referralNotes, setReferralNotes] = useState('')
  const [requestingReferral, setRequestingReferral] = useState(false)

  const [advancingId, setAdvancingId] = useState<string | null>(null)
  const [resultNotesById, setResultNotesById] = useState<Record<string, string>>({})

  const [escalating, setEscalating] = useState(false)
  const [escalationReason, setEscalationReason] = useState('')
  const [showEscalateForm, setShowEscalateForm] = useState(false)

  const [actionError, setActionError] = useState<string | null>(null)

  useEffect(() => {
    if (!canManage) return
    let cancelled = false
    // Narrowed to the case's own district first — a vet is far more likely
    // to want a nearby facility — then fall back to every facility if that
    // comes back empty (no facility yet on file for that exact district).
    // Never hardcode a facility list on the frontend; only ever widen the
    // same DB query (see facility_service.py).
    async function load() {
      try {
        const district = report.location.district
        const scoped = await apiClient.get<Facility[]>(`/facilities?district=${encodeURIComponent(district)}`)
        if (cancelled) return
        if (scoped.length > 0) {
          setFacilities(scoped)
        } else {
          const all = await apiClient.get<Facility[]>('/facilities')
          if (!cancelled) setFacilities(all)
        }
      } catch {
        if (!cancelled) setFacilitiesError(t('diagnostics.facilitiesLoadError'))
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [canManage, report.location.district, t])

  const hasOpenEscalation = report.escalations.some((e) => e.status === 'OPEN' || e.status === 'ACKNOWLEDGED')

  async function handleRequestReferral(e: FormEvent) {
    e.preventDefault()
    if (!facilityId) return
    setActionError(null)
    setRequestingReferral(true)
    try {
      const updated = await apiClient.post<HealthReportDetail>(`/vet/cases/${report.id}/diagnostic-referrals`, {
        facility_id: facilityId,
        sample_type: sampleType.trim() || null,
        notes: referralNotes.trim() || null,
      })
      onUpdate(updated)
      setFacilityId('')
      setSampleType('')
      setReferralNotes('')
    } catch (err) {
      setActionError(
        err instanceof ApiError ? String(err.detail ?? err.message) : t('diagnostics.referralRequestFailed'),
      )
    } finally {
      setRequestingReferral(false)
    }
  }

  async function handleAdvanceReferral(referral: DiagnosticReferral) {
    const nextStatus = REFERRAL_NEXT_STATUS[referral.status]
    if (!nextStatus) return
    setActionError(null)
    setAdvancingId(referral.id)
    try {
      const updated = await apiClient.put<HealthReportDetail>(
        `/vet/cases/${report.id}/diagnostic-referrals/${referral.id}/status`,
        { status: nextStatus, result_notes: resultNotesById[referral.id]?.trim() || null },
      )
      onUpdate(updated)
    } catch (err) {
      setActionError(err instanceof ApiError ? String(err.detail ?? err.message) : t('diagnostics.referralUpdateFailed'))
    } finally {
      setAdvancingId(null)
    }
  }

  async function handleEscalate(e: FormEvent) {
    e.preventDefault()
    if (!escalationReason.trim()) return
    setActionError(null)
    setEscalating(true)
    try {
      await apiClient.post(`/vet/cases/${report.id}/escalate`, { reason: escalationReason.trim() })
      const refreshed = await apiClient.get<HealthReportDetail>(`/health-reports/${report.id}`)
      onUpdate(refreshed)
      setEscalationReason('')
      setShowEscalateForm(false)
    } catch (err) {
      setActionError(err instanceof ApiError ? String(err.detail ?? err.message) : t('diagnostics.escalationFailed'))
    } finally {
      setEscalating(false)
    }
  }

  return (
    <>
      <Card>
        <h2 className="section-heading">
          <Icon name="flask" size={17} />
          {t('diagnostics.referralHeading')}
        </h2>
        <p className="section-hint">{t('diagnostics.referralHint')}</p>

        {report.diagnostic_referrals.length === 0 ? (
          <p className="section-hint">{t('diagnostics.noReferral')}</p>
        ) : (
          <ul className="record-list">
            {report.diagnostic_referrals.map((referral) => (
              <li key={referral.id} className="record-list-item">
                <div className="record-list-item-top">
                  <strong>{referral.facility.name}</strong>
                  <Badge tone={REFERRAL_STATUS_TONE[referral.status]}>{referralStatusLabel(t, referral.status)}</Badge>
                </div>
                <p className="section-hint">
                  {facilityTypeLabel(t, referral.facility.facility_type)} — {referral.facility.location.village},{' '}
                  {referral.facility.location.district}
                  {referral.facility.phone_number ? ` · ${referral.facility.phone_number}` : ''}
                </p>
                {referral.sample_type && (
                  <p className="section-hint">{t('diagnostics.sampleLabel', { type: referral.sample_type })}</p>
                )}
                {referral.notes && <p>{referral.notes}</p>}
                {referral.result_notes && (
                  <p>
                    <strong>{t('diagnostics.resultLabel')}</strong> {referral.result_notes}
                  </p>
                )}
                <p className="case-timeline-when">{t('diagnostics.requestedOn', { when: formatWhen(referral.requested_at) })}</p>

                {canManage && REFERRAL_NEXT_STATUS[referral.status] && (
                  <div className="form-actions" style={{ marginTop: '0.5rem' }}>
                    {REFERRAL_NEXT_STATUS[referral.status] === 'RESULT_AVAILABLE' && (
                      <textarea
                        placeholder={t('diagnostics.notesLabel')}
                        rows={2}
                        value={resultNotesById[referral.id] ?? ''}
                        onChange={(e) =>
                          setResultNotesById((prev) => ({ ...prev, [referral.id]: e.target.value }))
                        }
                      />
                    )}
                    <button
                      type="button"
                      className="button-secondary"
                      onClick={() => void handleAdvanceReferral(referral)}
                      disabled={advancingId === referral.id}
                    >
                      <Icon name="checkCircle" size={15} />
                      {advancingId === referral.id
                        ? t('diagnostics.savingButton')
                        : t('diagnostics.markStatus', {
                            status: referralStatusLabel(t, REFERRAL_NEXT_STATUS[referral.status]!).toLowerCase(),
                          })}
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}

        {canManage && (
          <form onSubmit={(e) => void handleRequestReferral(e)} className="form" style={{ marginTop: '0.75rem' }}>
            <h3 className="section-heading" style={{ fontSize: '0.95rem' }}>
              {t('diagnostics.requestNewHeading')}
            </h3>
            {facilitiesError && <Alert variant="error">{facilitiesError}</Alert>}
            <label>
              {t('diagnostics.facilityLabel')}
              <select value={facilityId} onChange={(e) => setFacilityId(e.target.value)} required>
                <option value="">{t('diagnostics.selectFacility')}</option>
                {facilities.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name} — {facilityTypeLabel(t, f.facility_type)} ({f.location.district})
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t('diagnostics.sampleTypeLabel')}
              <input
                value={sampleType}
                onChange={(e) => setSampleType(e.target.value)}
                placeholder={t('diagnostics.sampleTypePlaceholder')}
              />
            </label>
            <label>
              {t('diagnostics.notesLabel')}
              <textarea value={referralNotes} onChange={(e) => setReferralNotes(e.target.value)} rows={2} />
            </label>
            <div className="form-actions">
              <button type="submit" disabled={requestingReferral || !facilityId}>
                <Icon name="flask" size={16} />
                {requestingReferral ? t('diagnostics.requestingButton') : t('diagnostics.requestReferral')}
              </button>
            </div>
          </form>
        )}
      </Card>

      <Card>
        <h2 className="section-heading">
          <Icon name="alertTriangle" size={17} />
          {t('diagnostics.escalationHeading')}
        </h2>
        <p className="section-hint">{t('diagnostics.escalationHint')}</p>

        {report.escalations.length === 0 ? (
          <p className="section-hint">{t('diagnostics.noEscalation')}</p>
        ) : (
          <ul className="record-list">
            {report.escalations.map((escalation) => (
              <li key={escalation.id} className="record-list-item">
                <div className="record-list-item-top">
                  <strong>{escalation.district}</strong>
                  <Badge tone={ESCALATION_STATUS_TONE[escalation.status]}>
                    {escalationStatusLabel(t, escalation.status)}
                  </Badge>
                </div>
                <p>{escalation.reason}</p>
                {escalation.resolution_notes && (
                  <p className="section-hint">{t('diagnostics.resolutionLabel', { notes: escalation.resolution_notes })}</p>
                )}
                <p className="case-timeline-when">{t('diagnostics.escalatedOn', { when: formatWhen(escalation.created_at) })}</p>
              </li>
            ))}
          </ul>
        )}

        {canManage && !hasOpenEscalation && (
          <>
            {!showEscalateForm ? (
              <div className="form-actions">
                <button type="button" className="button-secondary" onClick={() => setShowEscalateForm(true)}>
                  <Icon name="alertTriangle" size={15} />
                  {t('diagnostics.escalateThisCase')}
                </button>
              </div>
            ) : (
              <form onSubmit={(e) => void handleEscalate(e)} className="form" style={{ marginTop: '0.5rem' }}>
                <label>
                  {t('diagnostics.escalationReasonLabel')}
                  <textarea
                    value={escalationReason}
                    onChange={(e) => setEscalationReason(e.target.value)}
                    rows={2}
                    required
                    placeholder={t('diagnostics.escalationReasonPlaceholder')}
                  />
                </label>
                <div className="form-actions">
                  <button type="submit" disabled={escalating || !escalationReason.trim()}>
                    <Icon name="alertTriangle" size={16} />
                    {escalating ? t('diagnostics.escalatingButton') : t('diagnostics.escalateButton')}
                  </button>
                  <button type="button" className="button-secondary" onClick={() => setShowEscalateForm(false)}>
                    {t('common.cancel')}
                  </button>
                </div>
              </form>
            )}
          </>
        )}

        {actionError && <Alert variant="error">{actionError}</Alert>}
      </Card>
    </>
  )
}
