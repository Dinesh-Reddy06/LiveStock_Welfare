import { useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'

import Alert from '../components/Alert'
import AuthShell from '../components/AuthShell'
import { useAuth } from '../context/AuthContext'
import type { Role } from '../types'
import { roleHomePath } from '../utils/roleHome'

/**
 * Defensive recovery screen (explicit requirement): reached when a Supabase
 * Auth account exists and the user has a valid session, but their
 * `profiles` row was never created (e.g. the network dropped mid-signup, or
 * the backend was briefly unreachable). Rather than silently landing the
 * user on a broken dashboard — or a "profile not found" error with no way
 * forward — this screen explains what happened in plain language and lets
 * them retry the same, idempotent profile-creation call.
 */
export default function FinishSetupPage() {
  const { profile, profileError, retryProfileCreation, session, signOut } = useAuth()
  const location = useLocation()
  // SignupPage passes the originally-chosen role/language along when it has
  // to route here — falls back to FARMER if this screen was reached another
  // way (e.g. a stale bookmark).
  const pending = (location.state as { role?: Role; preferredLanguage?: string } | null) ?? {}
  const [fullName, setFullName] = useState('')
  const [preferredLanguage, setPreferredLanguage] = useState(pending.preferredLanguage ?? 'en')
  const [busy, setBusy] = useState(false)
  const [localError, setLocalError] = useState<string | null>(null)

  if (!session) return <Navigate to="/login" replace />
  if (profile) return <Navigate to={roleHomePath(profile.role)} replace />

  async function handleRetry() {
    setBusy(true)
    setLocalError(null)
    try {
      await retryProfileCreation({
        fullName: fullName.trim() || 'Farmer',
        role: pending.role ?? 'FARMER',
        locationId: null,
        preferredLanguage,
      })
      // On success, `profile` becomes non-null and the redirect above fires
      // on re-render.
    } catch {
      setLocalError(
        'Still could not set up your profile. Please check your connection and try again, ' +
          'or contact support if this keeps happening.',
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Finish setting up your account">
      <Alert variant="info">
        Your login was created successfully, but we weren&apos;t able to finish setting up your
        farmer profile{profileError ? `: ${profileError}` : '.'} This can happen if the
        connection dropped partway through signup — nothing is broken, just try again below.
      </Alert>
      <div className="form">
        <label>
          Full name
          <input value={fullName} onChange={(e) => setFullName(e.target.value)} />
        </label>
        <label>
          Preferred language
          <select value={preferredLanguage} onChange={(e) => setPreferredLanguage(e.target.value)}>
            <option value="en">English</option>
            <option value="te">తెలుగు (Telugu)</option>
            <option value="hi">हिन्दी (Hindi)</option>
          </select>
        </label>
        {localError && <Alert variant="error">{localError}</Alert>}
        <button type="button" onClick={() => void handleRetry()} disabled={busy}>
          {busy ? 'Retrying…' : 'Retry setup'}
        </button>
        <button type="button" className="button-secondary" onClick={() => void signOut()} disabled={busy}>
          Sign out
        </button>
      </div>
    </AuthShell>
  )
}
