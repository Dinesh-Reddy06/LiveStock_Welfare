import { type FormEvent, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useQueryClient } from '@tanstack/react-query'

import { apiClient, ApiError } from '../api/apiClient'
import { useFacilities } from '../api/hooks'
import { qk } from '../api/queryKeys'
import type {
  Address,
  DiagnosticReferral,
  Facility,
  FacilityInput,
  FacilityType,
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
import AddressFields, { emptyAddress, isAddressComplete } from './AddressFields'
import { Badge } from './Badge'
import Card from './Card'
import Icon from './Icon'

const FACILITY_TYPES: FacilityType[] = ['LABORATORY', 'DISPENSARY', 'HOSPITAL', 'CLINIC']

interface DiagnosticsEscalationCardProps {
  report: HealthReportDetail
  // Only the vet who has actually claimed this case can request/advance a
  // referral or escalate — same rule the backend enforces (see
  // diagnostic_service.py / escalation_service.py docstrings). Everyone
  // else (the reporting farmer, an authorized para-vet) sees this section
  // read-only, which is also all the backend would accept from them.
  canManage: boolean
}

function formatWhen(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
}

/** MAJOR PHASE 1, sections F & G: sample collection / lab referral
 * lifecycle and case escalation — shared by the farmer's own report view,
 * the vet's case review, and a para-vet's case view. Never claims real
 * laboratory integration exists — this is a coordination/record-keeping
 * view over `diagnostic_referrals` / `case_escalations`. */
export default function DiagnosticsEscalationCard({ report, canManage }: DiagnosticsEscalationCardProps) {
  // This card used to push its updated report back to the parent page via an
  // `onUpdate` prop. Now that every view of a report reads one shared cache
  // entry, writing straight to that entry updates the parent page, the case
  // list and any other view of the same report at once — and removes the
  // prop-drilling.
  const queryClient = useQueryClient()

  function applyUpdatedReport(updated: HealthReportDetail) {
    queryClient.setQueryData(qk.reports.detail(report.id), updated)
  }

  const { t } = useTranslation()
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

  // req #10: a lightweight self-service registration form for a diagnostic
  // center/lab that isn't on file yet in this district — never a
  // system-wide facility list conjured to paper over an empty result.
  const [showRegisterForm, setShowRegisterForm] = useState(false)
  const [regName, setRegName] = useState('')
  const [regFacilityType, setRegFacilityType] = useState<FacilityType>('LABORATORY')
  const [regAddress, setRegAddress] = useState<Address>(emptyAddress())
  const [regPhone, setRegPhone] = useState('')
  const [registering, setRegistering] = useState(false)
  const [registerError, setRegisterError] = useState<string | null>(null)

  // req #10: STRICTLY scoped to the case's own district — a diagnostic
  // center in a different district is never shown here, and an empty result
  // is shown as exactly that (never widened to "every facility in the
  // system", which would misrepresent coverage that doesn't exist and could
  // route a sample somewhere impractically far away).
  //
  // Cached per district and only enabled for a vet who can actually manage
  // this case, so a read-only viewer never requests it at all.
  const facilitiesQuery = useFacilities(canManage ? report.location.district : undefined)
  const facilities = facilitiesQuery.data ?? []
  const facilitiesLoading = canManage && facilitiesQuery.isPending
  const facilitiesError = facilitiesQuery.isError ? t('diagnostics.facilitiesLoadError') : null

  async function handleRegisterFacility(e: FormEvent) {
    e.preventDefault()
    if (!regName.trim() || !isAddressComplete(regAddress)) return
    setRegisterError(null)
    setRegistering(true)
    try {
      const payload: FacilityInput = {
        name: regName.trim(),
        facility_type: regFacilityType,
        address: regAddress,
        phone_number: regPhone.trim() || null,
      }
      const created = await apiClient.post<Facility>('/facilities', payload)
      // Pull the new facility into the cached district list so it appears in
      // the picker immediately.
      await facilitiesQuery.refetch()
      setFacilityId(created.id)
      setRegName('')
      setRegAddress(emptyAddress())
      setRegPhone('')
      setShowRegisterForm(false)
    } catch (err) {
      setRegisterError(
        err instanceof ApiError ? String(err.detail ?? err.message) : t('diagnostics.registerFacilityFailed'),
      )
    } finally {
      setRegistering(false)
    }
  }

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
      applyUpdatedReport(updated)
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
      applyUpdatedReport(updated)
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
      applyUpdatedReport(refreshed)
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
          <div style={{ marginTop: '0.75rem' }}>
            <h3 className="section-heading" style={{ fontSize: '0.95rem' }}>
              {t('diagnostics.requestNewHeading')}
            </h3>
            {facilitiesError && <Alert variant="error">{facilitiesError}</Alert>}

            {/* req #10: never invent or fall back to a system-wide facility
                list — an empty, district-scoped result is shown honestly,
                with the option to register a real one. */}
            {!facilitiesLoading && !facilitiesError && facilities.length === 0 && (
              <p className="section-hint">
                {t('diagnostics.noRegisteredCenters', { district: report.location.district })}
              </p>
            )}

            {facilities.length > 0 && (
              <form onSubmit={(e) => void handleRequestReferral(e)} className="form">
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

            {!showRegisterForm ? (
              <div className="form-actions" style={{ marginTop: '0.5rem' }}>
                <button type="button" className="button-secondary" onClick={() => setShowRegisterForm(true)}>
                  <Icon name="flask" size={15} />
                  {t('diagnostics.registerFacility')}
                </button>
              </div>
            ) : (
              <form onSubmit={(e) => void handleRegisterFacility(e)} className="form" style={{ marginTop: '0.5rem' }}>
                <h4 className="section-heading" style={{ fontSize: '0.88rem' }}>
                  {t('diagnostics.registerFacilityHeading')}
                </h4>
                <p className="section-hint">{t('diagnostics.registerFacilityHint')}</p>
                <label>
                  {t('diagnostics.facilityNameLabel')}
                  <input value={regName} onChange={(e) => setRegName(e.target.value)} required />
                </label>
                <label>
                  {t('diagnostics.facilityTypeLabel')}
                  <select value={regFacilityType} onChange={(e) => setRegFacilityType(e.target.value as FacilityType)}>
                    {FACILITY_TYPES.map((type) => (
                      <option key={type} value={type}>
                        {facilityTypeLabel(t, type)}
                      </option>
                    ))}
                  </select>
                </label>
                {/* No pin: a facility record stores an address, not a
                    coordinate, so a marker dropped here would be collected
                    and discarded. */}
                <AddressFields value={regAddress} onChange={setRegAddress} hidePicker />
                <label>
                  {t('diagnostics.facilityPhoneLabel')}
                  <input
                    type="tel"
                    value={regPhone}
                    onChange={(e) => setRegPhone(e.target.value)}
                    autoComplete="tel"
                  />
                </label>
                {registerError && <Alert variant="error">{registerError}</Alert>}
                <div className="form-actions">
                  <button type="submit" disabled={registering || !regName.trim() || !isAddressComplete(regAddress)}>
                    <Icon name="checkCircle" size={16} />
                    {registering ? t('diagnostics.registeringButton') : t('diagnostics.registerFacilitySubmit')}
                  </button>
                  <button type="button" className="button-secondary" onClick={() => setShowRegisterForm(false)}>
                    {t('common.cancel')}
                  </button>
                </div>
              </form>
            )}
          </div>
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
