import { type FormEvent, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'

import Alert from '../components/Alert'
import AddressFields, { emptyAddress, isAddressComplete } from '../components/AddressFields'
import AuthShell from '../components/AuthShell'
import { useAuth } from '../context/AuthContext'
import type { Address, Role } from '../types'
import { roleHomePath } from '../utils/roleHome'

// Self-service signup covers all four Requirements Lock roles: farmers (the
// primary users), veterinarians (needed so the Vet Assistance & Case
// Management workflow can be demonstrated end-to-end), officials (so the
// Community Surveillance dashboard can likewise be tried end-to-end), and
// para-veterinary workers, for the same "demonstrate the workflow
// end-to-end" reason as vets/officials.
function signupRoles(t: TFunction): { value: Role; label: string; description: string }[] {
  return [
    { value: 'FARMER', label: t('auth.signup.roleFarmerLabel'), description: t('auth.signup.roleFarmerDescription') },
    { value: 'VETERINARIAN', label: t('auth.signup.roleVetLabel'), description: t('auth.signup.roleVetDescription') },
    {
      value: 'PARA_VET',
      label: t('auth.signup.roleParaVetLabel'),
      description: t('auth.signup.roleParaVetDescription'),
    },
    {
      value: 'OFFICIAL',
      label: t('auth.signup.roleOfficialLabel'),
      description: t('auth.signup.roleOfficialDescription'),
    },
  ]
}

export default function SignupPage() {
  const { t } = useTranslation()
  const { signUp } = useAuth()
  const navigate = useNavigate()
  const [role, setRole] = useState<Role>('FARMER')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [phoneNumber, setPhoneNumber] = useState('')
  const [preferredLanguage, setPreferredLanguage] = useState('en')
  const [address, setAddress] = useState<Address>(emptyAddress())
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const signupRoleOptions = signupRoles(t)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)

    // req #1: phone and own address are mandatory for every role.
    if (!phoneNumber.trim()) {
      setError(t('auth.signup.phoneRequired'))
      return
    }
    if (!isAddressComplete(address)) {
      setError(t('auth.signup.addressRequired'))
      return
    }

    setSubmitting(true)
    try {
      const { profileReady } = await signUp({
        email,
        password,
        fullName,
        role,
        address,
        preferredLanguage,
        phoneNumber: phoneNumber.trim(),
      })
      if (profileReady) {
        navigate(roleHomePath(role))
      } else {
        // Auth account created, but the profile row failed to save (see
        // AuthContext.signUp) — carry the originally-chosen role, phone, and
        // address along so the retry screen doesn't ask for them again or
        // default a vet signup back to FARMER.
        navigate('/finish-setup', { state: { role, preferredLanguage, phoneNumber: phoneNumber.trim(), address } })
      }
    } catch (err) {
      // A real signup failure (e.g. email already registered) — nothing was
      // created, so it's safe to show this directly on the form.
      setError(err instanceof Error ? err.message : t('auth.signup.failed'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthShell title={t('auth.signup.title')} subtitle={t('auth.signup.subtitle')}>
      <form onSubmit={handleSubmit} className="form">
        <div className="radio-group" role="radiogroup" aria-label="Account type">
          {signupRoleOptions.map((option) => (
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
          {t('auth.signup.fullName')}
          <input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
        </label>
        <label>
          {t('auth.signup.email')}
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            autoComplete="email"
          />
        </label>
        <label>
          {t('auth.signup.password')}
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
          {t('auth.signup.preferredLanguage')}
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
            placeholder={role === 'FARMER' ? t('auth.signup.phonePlaceholderFarmer') : t('auth.signup.phonePlaceholderOther')}
            autoComplete="tel"
            required
          />
        </label>

        <h2 className="section-heading" style={{ fontSize: '0.95rem' }}>
          {t('auth.signup.addressHeading')}
        </h2>
        <p className="section-hint">{t('auth.signup.addressHint')}</p>
        <AddressFields value={address} onChange={setAddress} />

        {error && <Alert variant="error">{error}</Alert>}
        <button type="submit" disabled={submitting}>
          {submitting ? t('auth.signup.submitting') : t('auth.signup.submit')}
        </button>
      </form>
      <p className="auth-switch">
        {t('auth.signup.haveAccount')} <Link to="/login">{t('auth.signup.logIn')}</Link>
      </p>
    </AuthShell>
  )
}
