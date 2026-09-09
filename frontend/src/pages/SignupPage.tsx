import { type FormEvent, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'

import Alert from '../components/Alert'
import AddressFields, { emptyAddress, isAddressComplete } from '../components/AddressFields'
import AuthShell from '../components/AuthShell'
import RoleCoverageFields, {
  emptyRoleCoverage,
  isRoleCoverageComplete,
  type RoleCoverageValue,
} from '../components/RoleCoverageFields'
import Icon from '../components/Icon'
import VerificationDocumentUploader from '../components/VerificationDocumentUploader'
import { useAuth } from '../context/AuthContext'
import type { Address, Profile, Role } from '../types'
import { roleHomePath } from '../utils/roleHome'

const _PROFESSIONAL_ROLES: Role[] = ['VETERINARIAN', 'PARA_VET', 'OFFICIAL']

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
  const { t, i18n } = useTranslation()
  const { signUp } = useAuth()
  const navigate = useNavigate()
  const [role, setRole] = useState<Role>('FARMER')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [phoneNumber, setPhoneNumber] = useState('')
  const [preferredLanguage, setPreferredLanguage] = useState('en')
  const [address, setAddress] = useState<Address>(emptyAddress())
  // PHASE 1 (items 7/9/10): role-specific registration fields — only
  // rendered/required for VETERINARIAN/PARA_VET/OFFICIAL (see
  // RoleCoverageFields), collected once and never editable again.
  const [coverage, setCoverage] = useState<RoleCoverageValue>(emptyRoleCoverage())
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  // PHASE 2 (2026), items 1/2/3: once the auth identity + PENDING profile
  // exist for a professional role, this page's second step collects their
  // verification documents before sending them on to the pending-status
  // page — there's no dashboard for a PENDING account to land on instead.
  const [createdProfile, setCreatedProfile] = useState<Profile | null>(null)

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
    if (!isRoleCoverageComplete(role, coverage)) {
      setError(
        role === 'OFFICIAL' ? t('auth.signup.jurisdictionRequired') : t('auth.signup.coverageRequired'),
      )
      return
    }

    setSubmitting(true)
    try {
      const { profileReady, profile } = await signUp({
        email,
        password,
        fullName,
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
      if (profileReady && profile && _PROFESSIONAL_ROLES.includes(role)) {
        // PENDING accounts have no dashboard to go to — collect their
        // verification documents right here instead of navigating away.
        setCreatedProfile(profile)
      } else if (profileReady) {
        navigate(roleHomePath(role))
      } else {
        // Auth account created, but the profile row failed to save (see
        // AuthContext.signUp) — carry the originally-chosen role, phone,
        // address and coverage along so the retry screen doesn't ask for
        // them again or default a vet signup back to FARMER.
        navigate('/finish-setup', {
          state: { role, preferredLanguage, phoneNumber: phoneNumber.trim(), address, coverage },
        })
      }
    } catch (err) {
      // A real signup failure (e.g. email already registered) — nothing was
      // created, so it's safe to show this directly on the form.
      setError(err instanceof Error ? err.message : t('auth.signup.failed'))
    } finally {
      setSubmitting(false)
    }
  }

  if (createdProfile) {
    return (
      <AuthShell title={t('auth.signup.documentsTitle')} subtitle={t('auth.signup.documentsSubtitle')}>
        <VerificationDocumentUploader />
        <button type="button" onClick={() => navigate('/account-status')} style={{ marginTop: '1rem' }}>
          {t('auth.signup.documentsContinue')}
        </button>
      </AuthShell>
    )
  }

  return (
    <AuthShell title={t('auth.signup.title')} subtitle={t('auth.signup.subtitle')} className="auth-page-signup">
      <form onSubmit={handleSubmit} className="form signup-form">
        <div className="signup-form-section signup-role-section">
          <div className="signup-section-heading">
            <span className="signup-section-kicker">01</span>
            <div>
              <h2>{t('auth.signup.roleHeading')}</h2>
              <p>{t('auth.signup.roleHint')}</p>
            </div>
          </div>
          <div className="signup-role-grid" role="radiogroup" aria-label="Account type">
            {signupRoleOptions.map((option) => (
              <label
                key={option.value}
                className={`signup-role-card${role === option.value ? ' signup-role-card-selected' : ''}`}
                title={option.description}
              >
                <input
                  type="radio"
                  name="role"
                  checked={role === option.value}
                  onChange={() => setRole(option.value)}
                />
                <span className="signup-role-card-copy">
                  <strong>{option.label}</strong>
                  <small>{option.description}</small>
                </span>
                <span className="signup-role-card-check" aria-hidden="true">
                  <Icon name="checkCircle" size={17} />
                </span>
              </label>
            ))}
          </div>
        </div>

        <div className="signup-form-section signup-account-section">
          <div className="signup-section-heading">
            <span className="signup-section-kicker">02</span>
            <div>
              <h2>{t('auth.signup.accountHeading')}</h2>
              <p>{t('auth.signup.accountHint')}</p>
            </div>
          </div>
          <div className="signup-field-grid">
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
            <label>
              {t('auth.signup.preferredLanguage')}
              <select
                value={preferredLanguage}
                onChange={(e) => {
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
          </div>
        </div>

        <div className="signup-form-section signup-address-section">
          <div className="signup-section-heading">
            <span className="signup-section-kicker">03</span>
            <div>
              <h2>{t('auth.signup.addressHeading')}</h2>
              <p>{t('auth.signup.addressHint')}</p>
            </div>
          </div>
          <AddressFields
            value={address}
            onChange={setAddress}
            hidePicker={role === 'OFFICIAL'}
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
        </div>

        <div className="signup-form-section signup-coverage-section">
          <RoleCoverageFields role={role} value={coverage} onChange={setCoverage} state={address.state} />
        </div>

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
