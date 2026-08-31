import { useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import Alert from '../components/Alert'
import AddressFields, { emptyAddress, isAddressComplete } from '../components/AddressFields'
import AuthShell from '../components/AuthShell'
import { useAuth } from '../context/AuthContext'
import type { Address, Role } from '../types'
import { roleHomePath } from '../utils/roleHome'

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
  const { t } = useTranslation()
  const { profile, profileError, retryProfileCreation, session, signOut } = useAuth()
  const location = useLocation()
  // SignupPage passes the originally-chosen role/language/phone/address
  // along when it has to route here — falls back to FARMER/empty if this
  // screen was reached another way (e.g. a stale bookmark).
  const pending =
    (location.state as { role?: Role; preferredLanguage?: string; phoneNumber?: string; address?: Address } | null) ??
    {}
  const [fullName, setFullName] = useState('')
  const [preferredLanguage, setPreferredLanguage] = useState(pending.preferredLanguage ?? 'en')
  const [phoneNumber, setPhoneNumber] = useState(pending.phoneNumber ?? '')
  const [address, setAddress] = useState<Address>(pending.address ?? emptyAddress())
  const [busy, setBusy] = useState(false)
  const [localError, setLocalError] = useState<string | null>(null)

  if (!session) return <Navigate to="/login" replace />
  if (profile) return <Navigate to={roleHomePath(profile.role)} replace />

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
    setBusy(true)
    try {
      await retryProfileCreation({
        fullName: fullName.trim() || 'Farmer',
        role: pending.role ?? 'FARMER',
        address,
        preferredLanguage,
        phoneNumber: phoneNumber.trim(),
      })
      // On success, `profile` becomes non-null and the redirect above fires
      // on re-render.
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
      <div className="form">
        <label>
          {t('auth.finishSetup.fullName')}
          <input value={fullName} onChange={(e) => setFullName(e.target.value)} />
        </label>
        <label>
          {t('auth.finishSetup.preferredLanguage')}
          <select value={preferredLanguage} onChange={(e) => setPreferredLanguage(e.target.value)}>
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
        <AddressFields value={address} onChange={setAddress} />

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
