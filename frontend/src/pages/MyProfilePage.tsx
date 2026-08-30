import { type FormEvent, useEffect, useState } from 'react'

import { ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import Card from '../components/Card'
import Icon from '../components/Icon'
import { useAuth } from '../context/AuthContext'

// Scope is deliberately limited to what was asked for: name, preferred
// language, and phone number. `location_id` is part of the profile but has
// no editing UI here yet, so submits carry the profile's existing value
// through unchanged rather than clearing it.
export default function MyProfilePage() {
  const { profile, updateProfile } = useAuth()

  const [fullName, setFullName] = useState(profile?.full_name ?? '')
  const [preferredLanguage, setPreferredLanguage] = useState(profile?.preferred_language ?? 'en')
  const [phoneNumber, setPhoneNumber] = useState(profile?.phone_number ?? '')

  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [savedMessage, setSavedMessage] = useState<string | null>(null)

  // Re-sync local form state if the profile in context changes (e.g. after
  // a successful save updates it) — keeps the form from drifting out of
  // sync with what's actually stored.
  useEffect(() => {
    if (!profile) return
    setFullName(profile.full_name)
    setPreferredLanguage(profile.preferred_language)
    setPhoneNumber(profile.phone_number ?? '')
  }, [profile])

  if (!profile) return <p className="loading-text">Loading…</p>

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)
    setSavedMessage(null)

    setSubmitting(true)
    try {
      await updateProfile({
        full_name: fullName.trim(),
        preferred_language: preferredLanguage,
        location_id: profile ? profile.location_id : null,
        phone_number: phoneNumber.trim() || null,
      })
      setSavedMessage('Your profile has been updated.')
    } catch (err) {
      const message =
        err instanceof ApiError ? String(err.detail ?? err.message) : 'Could not save your profile.'
      setFormError(message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="page page-narrow">
      <div>
        <h1>My profile</h1>
        <p className="page-header-description">Keep your details up to date for follow-up on reports.</p>
      </div>

      <Card>
        <form onSubmit={handleSubmit} className="form">
          <label>
            Full name
            <input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
          </label>

          <label>
            Preferred language
            <select value={preferredLanguage} onChange={(e) => setPreferredLanguage(e.target.value)}>
              <option value="en">English</option>
              <option value="te">తెలుగు (Telugu)</option>
              <option value="hi">हिन्दी (Hindi)</option>
            </select>
          </label>

          <label>
            Phone number (optional)
            <input
              type="tel"
              value={phoneNumber}
              onChange={(e) => setPhoneNumber(e.target.value)}
              placeholder="For follow-up on your reports"
              autoComplete="tel"
            />
          </label>
          <p className="section-hint">
            Kept private — only used for follow-up on your own reports, and only visible to you here.
          </p>

          {formError && <Alert variant="error">{formError}</Alert>}
          {savedMessage && <Alert variant="success">{savedMessage}</Alert>}

          <div className="form-actions">
            <button type="submit" disabled={submitting}>
              <Icon name="checkCircle" size={16} />
              {submitting ? 'Saving…' : 'Save changes'}
            </button>
          </div>
        </form>
      </Card>
    </div>
  )
}
