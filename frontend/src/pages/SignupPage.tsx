import { type FormEvent, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import Alert from '../components/Alert'
import AuthShell from '../components/AuthShell'
import { useAuth } from '../context/AuthContext'
import type { Role } from '../types'
import { roleHomePath } from '../utils/roleHome'

// Self-service signup is offered for the three roles that make sense
// without an admin provisioning step: farmers (the primary users),
// veterinarians (needed so the Vet Assistance & Case Management workflow
// can be demonstrated end-to-end), and officials (so the Community
// Surveillance dashboard can likewise be tried end-to-end). FIELD_WORKER
// accounts are out of scope here — those would realistically be
// provisioned differently, not self-signed-up.
const SIGNUP_ROLES: { value: Role; label: string; description: string }[] = [
  { value: 'FARMER', label: 'Farmer', description: 'Report animal health issues and track your herd.' },
  { value: 'VETERINARIAN', label: 'Veterinarian', description: 'Review and handle veterinary assistance cases.' },
  {
    value: 'OFFICIAL',
    label: 'Official',
    description: 'Monitor community-level disease surveillance and early-warning alerts.',
  },
]

export default function SignupPage() {
  const { signUp } = useAuth()
  const navigate = useNavigate()
  const [role, setRole] = useState<Role>('FARMER')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [phoneNumber, setPhoneNumber] = useState('')
  const [preferredLanguage, setPreferredLanguage] = useState('en')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      const { profileReady } = await signUp({
        email,
        password,
        fullName,
        role,
        locationId: null,
        preferredLanguage,
        phoneNumber: phoneNumber.trim() || null,
      })
      if (profileReady) {
        navigate(roleHomePath(role))
      } else {
        // Auth account created, but the profile row failed to save (see
        // AuthContext.signUp) — carry the originally-chosen role along so
        // the retry screen doesn't default a vet signup back to FARMER.
        navigate('/finish-setup', { state: { role, preferredLanguage } })
      }
    } catch (err) {
      // A real signup failure (e.g. email already registered) — nothing was
      // created, so it's safe to show this directly on the form.
      setError(err instanceof Error ? err.message : 'Signup failed. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthShell title="Create an account" subtitle="Choose your role to get started.">
      <form onSubmit={handleSubmit} className="form">
        <div className="radio-group" role="radiogroup" aria-label="Account type">
          {SIGNUP_ROLES.map((option) => (
            <label
              key={option.value}
              className={`radio-chip${role === option.value ? ' radio-chip-selected' : ''}`}
              title={option.description}
            >
              <input
                type="radio"
                name="role"
                checked={role === option.value}
                onChange={() => setRole(option.value)}
              />
              {option.label}
            </label>
          ))}
        </div>

        <label>
          Full name
          <input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
        </label>
        <label>
          Email
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            autoComplete="email"
          />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            minLength={6}
            autoComplete="new-password"
          />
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
            placeholder={role === 'FARMER' ? 'For follow-up on your reports' : 'Optional contact number'}
            autoComplete="tel"
          />
        </label>
        {error && <Alert variant="error">{error}</Alert>}
        <button type="submit" disabled={submitting}>
          {submitting ? 'Creating account…' : 'Sign up'}
        </button>
      </form>
      <p className="auth-switch">
        Already have an account? <Link to="/login">Log in</Link>
      </p>
    </AuthShell>
  )
}
