import { useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import Alert from '../components/Alert'
import AddressFields, { emptyAddress, isAddressComplete } from '../components/AddressFields'
import AuthShell from '../components/AuthShell'
import RoleCoverageFields, {
  emptyRoleCoverage,
  isRoleCoverageComplete,
  type RoleCoverageValue,
} from '../components/RoleCoverageFields'
import { useAuth } from '../context/AuthContext'
import type { Address, Role } from '../types'
import { postAuthPath } from '../utils/roleHome'

/**
 * Defensive recovery screen (explicit requirement): reached when a Supabase
 * Auth account exists and the user has a valid session, but their
 * `profiles` row was never created (e.g. the network dropped mid-signup, or
 * the backend was briefly unreachable). Rather than silently landing the
 * user on a broken dashboard — or a "profile not found" error with no way
 * forward — this screen explains what happened in plain language and lets
 * them retry the same, idempotent profile-creation call.
 *
 * req #1: the backend's ProfileCreate now requires a phone number and a
 * complete own address, same as normal signup — so this retry screen must
 * collect them too (SignupPage carries the values the user already typed
 * along in navigation state so they aren't asked twice, but they stay
 * editable here in case that's what needs fixing before the retry works).
 */
export default function FinishSetupPage() {
  const { t, i18n } = useTranslation()
  const { profile, profileLoading, profileError, retryProfileCreation, session, signOut } = useAuth()
  const location = useLocation()
  // SignupPage passes the originally-chosen role/language/phone/address
  // along when it has to route here — falls back to FARMER/empty if this
  // screen was reached another way (e.g. a stale bookmark).
  const pending =
    (location.state as {
      role?: Role
      preferredLanguage?: string
      phoneNumber?: string
      address?: Address
      coverage?: RoleCoverageValue
    } | null) ?? {}
  const [fullName, setFullName] = useState('')
  const [preferredLanguage, setPreferredLanguage] = useState(pending.preferredLanguage ?? 'en')
  const [phoneNumber, setPhoneNumber] = useState(pending.phoneNumber ?? '')
  const [address, setAddress] = useState<Address>(pending.address ?? emptyAddress())
  // PHASE 1 (items 7/9/10): same role-specific fields as SignupPage, kept
  // in sync via navigation state so a retry doesn't ask for them twice.
  const [coverage, setCoverage] = useState<RoleCoverageValue>(pending.coverage ?? emptyRoleCoverage())
  const [busy, setBusy] = useState(false)
  const [localError, setLocalError] = useState<string | null>(null)
  const role: Role = pending.role ?? 'FARMER'

  if (!session) return <Navigate to="/login" replace />
  // PHASE 1 BUG FIX (item 2): wait for a real answer on whether a profile
  // exists before deciding to show this retry form — otherwise a user who
  // bookmarked/refreshed this URL but actually HAS a profile sees a flash
  // of "let's finish setting up your account" while the fetch is in
  // flight, right before bouncing back to their dashboard.
  if (profileLoading) return <p className="loading-text">{t('common.loading')}</p>
  if (profile) return <Navigate to={postAuthPath(profile)} replace />

  async function handleRetry() {
    setLocalError(null)
    if (!phoneNumber.trim()) {
      setLocalError(t('auth.signup.phoneRequired'))
      return
    }
    if (!isAddressComplete(address)) {
      setLocalError(t('auth.signup.addressRequired'))
      return
    }
    if (!isRoleCoverageComplete(role, coverage)) {
      setLocalError(role === 'OFFICIAL' ? t('auth.signup.jurisdictionRequired') : t('auth.signup.coverageRequired'))
      return
    }
    setBusy(true)
    try {
      await retryProfileCreation({
        fullName: fullName.trim() || 'Farmer',
        role,
        address,
        preferredLanguage,
        phoneNumber: phoneNumber.trim(),
        primaryDistrict: coverage.primaryDistrict.trim() || undefined,
        // Sent as {name, village_id} pairs: the id is what the backend
        // matches a case's village against. A village typed by hand keeps
        // a null id and falls back to name matching server-side.
        serviceVillages: coverage.serviceVillages
          .map((v) => ({ name: v.name.trim(), village_id: v.village_id }))
          .filter((v) => v.name),
        department: coverage.department.trim() || undefined,
        designation: coverage.designation.trim() || undefined,
        professionalIdNumber: coverage.professionalIdNumber.trim() || undefined,
      })
      // On success, `profile` becomes non-null and the redirect above fires
      // on re-render — to /account-status for a PENDING professional (see
      // postAuthPath), who can upload verification documents from there.
    } catch {
      setLocalError(t('auth.finishSetup.retryFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title={t('auth.finishSetup.title')}>
      <Alert variant="info">
        {profileError
          ? t('auth.finishSetup.infoWithError', { error: profileError })
          : t('auth.finishSetup.infoNoError')}
      </Alert>
      <div className="form auth-form finish-setup-form">
        <label>
          {t('auth.finishSetup.fullName')}
          <input value={fullName} onChange={(e) => setFullName(e.target.value)} />
        </label>
        <label>
          {t('auth.finishSetup.preferredLanguage')}
          <select
            value={preferredLanguage}
            onChange={(e) => {
              // Same fix as SignupPage.tsx (issue #4) -- this screen is
              // still part of account creation (a signup retry after the
              // profile row failed to save), so it has the same bug and the
              // same fix: actually switch the UI language, not just the
              // value that gets sent on retry.
              const next = e.target.value
              setPreferredLanguage(next)
              void i18n.changeLanguage(next)
            }}
          >
            <option value="en">English</option>
            <option value="te">తెలుగు (Telugu)</option>
            <option value="hi">हिन्दी (Hindi)</option>
          </select>
        </label>
        <label>
          {t('auth.signup.phoneNumber')}
          <input
            type="tel"
            value={phoneNumber}
            onChange={(e) => setPhoneNumber(e.target.value)}
            autoComplete="tel"
            required
          />
        </label>
        <h2 className="section-heading" style={{ fontSize: '0.95rem' }}>
          {t('auth.signup.addressHeading')}
        </h2>
        <p className="section-hint">{t('auth.signup.addressHint')}</p>
        <AddressFields
          value={address}
          onChange={setAddress}
          // An official's jurisdiction is a district; there is no point on
          // the ground to pin, and asking for one would imply a precision
          // their role does not have.
          hidePicker={role === 'OFFICIAL'}
          // For a vet or para-vet this pin is their CLINIC/BASE — where they
          // travel from — which is a different thing from the villages they
          // serve. For a farmer it is their farm.
          pickerLabel={
            role === 'VETERINARIAN' || role === 'PARA_VET'
              ? t('locationPicker.clinicLabel')
              : undefined
          }
          pickerHint={
            role === 'VETERINARIAN' || role === 'PARA_VET'
              ? t('locationPicker.clinicHint')
              : undefined
          }
        />

        <RoleCoverageFields role={role} value={coverage} onChange={setCoverage} state={address.state} />

        {localError && <Alert variant="error">{localError}</Alert>}
        <button type="button" onClick={() => void handleRetry()} disabled={busy}>
          {busy ? t('auth.finishSetup.retrying') : t('auth.finishSetup.retry')}
        </button>
        <button type="button" className="button-secondary" onClick={() => void signOut()} disabled={busy}>
          {t('auth.finishSetup.signOut')}
        </button>
      </div>
    </AuthShell>
  )
}
