import { type FormEvent, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import Card from '../components/Card'
import Icon from '../components/Icon'
import { useAuth } from '../context/AuthContext'

/**
 * PHASE 1 (item 3, "prototype location rule"): a registered address, and
 * (for Vet/Para-Vet/Official) service-area villages/jurisdiction, are
 * collected exactly once at signup and are DISPLAY-ONLY here from then on —
 * this page no longer renders AddressFields or DistrictAssignmentCard, and
 * never sends `address`/service-area data back to the API. Only full name,
 * preferred language and phone number stay self-service (see
 * AuthContext.updateProfile, and ProfileUpdate on the backend, which no
 * longer even accepts an address).
 */
export default function MyProfilePage() {
  const { t, i18n } = useTranslation()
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

  if (!profile) return <p className="loading-text">{t('common.loading')}</p>

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)
    setSavedMessage(null)

    if (!phoneNumber.trim()) {
      setFormError(t('auth.signup.phoneRequired'))
      return
    }

    setSubmitting(true)
    try {
      await updateProfile({
        full_name: fullName.trim(),
        preferred_language: preferredLanguage,
        phone_number: phoneNumber.trim(),
      })
      setSavedMessage(t('profile.saveSuccess'))
    } catch (err) {
      const message = err instanceof ApiError ? String(err.detail ?? err.message) : t('profile.saveFailed')
      setFormError(message)
    } finally {
      setSubmitting(false)
    }
  }

  const address = profile.address

  return (
    <div className="page page-narrow">
      <div>
        <h1>{t('profile.heading')}</h1>
        <p className="page-header-description">{t('profile.description')}</p>
      </div>

      <Card>
        <form onSubmit={handleSubmit} className="form">
          <label>
            {t('profile.fullName')}
            <input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
          </label>

          <label>
            {t('profile.preferredLanguage')}
            <select
              value={preferredLanguage}
              onChange={(e) => {
                // Same consistency fix as the signup flow (issue #4's own
                // requirement: "language selector behavior must remain
                // consistent with the rest of the application") -- switch
                // the UI immediately rather than only staging a value for
                // the next Save Changes.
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
            {t('profile.phoneNumber')}
            <input
              type="tel"
              value={phoneNumber}
              onChange={(e) => setPhoneNumber(e.target.value)}
              placeholder={t('profile.phonePlaceholder')}
              autoComplete="tel"
            />
          </label>
          <p className="section-hint">{t('profile.phonePrivacyHint')}</p>

          {formError && <Alert variant="error">{formError}</Alert>}
          {savedMessage && <Alert variant="success">{savedMessage}</Alert>}

          <div className="form-actions">
            <button type="submit" disabled={submitting}>
              <Icon name="checkCircle" size={16} />
              {submitting ? t('common.saving') : t('common.saveChanges')}
            </button>
          </div>
        </form>
      </Card>

      <Card>
        <h2 className="section-heading">
          <Icon name="mapPin" size={17} />
          {t('profile.addressHeading')}
        </h2>
        <p className="section-hint">{t('profile.registeredLocationHint')}</p>
        {address ? (
          <dl className="detail-list">
            <div>
              <dt>{t('address.village')}</dt>
              <dd>{address.village}</dd>
            </div>
            {/* Locality and PIN were being collected at signup and then
                never shown back. They are the two fields that disambiguate
                a repeated village name, so a farmer who typed them should
                be able to check they were stored correctly. */}
            {address.locality && (
              <div>
                <dt>{t('address.localityOptional')}</dt>
                <dd>{address.locality}</dd>
              </div>
            )}
            {address.block && (
              <div>
                <dt>{t('address.blockOptional')}</dt>
                <dd>{address.block}</dd>
              </div>
            )}
            <div>
              <dt>{t('address.district')}</dt>
              <dd>{address.district}</dd>
            </div>
            <div>
              <dt>{t('address.state')}</dt>
              <dd>{address.state}</dd>
            </div>
            {address.pincode && (
              <div>
                <dt>{t('address.pincodeOptional')}</dt>
                <dd>{address.pincode}</dd>
              </div>
            )}
            {/* The pin itself, when there is one. Shown as coordinates
                rather than a second map: this page is display-only by
                design (the registered-once location rule), and a map here
                would invite an edit that is deliberately not offered. */}
            {profile.latitude !== null && profile.longitude !== null && (
              <div>
                <dt>
                  {profile.role === 'VETERINARIAN' || profile.role === 'PARA_VET'
                    ? t('locationPicker.clinicLabel')
                    : t('locationPicker.label')}
                </dt>
                <dd>
                  {t('locationPicker.pinned', {
                    lat: profile.latitude.toFixed(6),
                    lon: profile.longitude.toFixed(6),
                  })}
                </dd>
              </div>
            )}
          </dl>
        ) : (
          <p className="section-hint">{t('profile.noAddressOnFile')}</p>
        )}
      </Card>

      {(profile.role === 'VETERINARIAN' || profile.role === 'PARA_VET') && (
        <Card>
          <h2 className="section-heading">
            <Icon name="mapPin" size={17} />
            {t('profile.vetServiceAreasTitle')}
          </h2>
          <p className="section-hint">
            {profile.role === 'VETERINARIAN'
              ? t('profile.vetServiceAreasDescription')
              : t('profile.paraVetServiceAreasDescription')}
          </p>
          {profile.primary_district ? (
            <dl className="detail-list">
              <div>
                <dt>{t('profile.primaryDistrictLabel')}</dt>
                <dd>{profile.primary_district}</dd>
              </div>
              <div>
                <dt>{t('profile.serviceAreaVillagesLabel')}</dt>
                <dd>{profile.service_areas.join(', ')}</dd>
              </div>
            </dl>
          ) : (
            <p className="section-hint">{t('vetDashboard.showingEveryDistrict')}</p>
          )}
        </Card>
      )}

      {profile.role === 'OFFICIAL' && (
        <Card>
          <h2 className="section-heading">
            <Icon name="shield" size={17} />
            {t('profile.officialJurisdictionTitle')}
          </h2>
          <p className="section-hint">{t('profile.officialJurisdictionDescription')}</p>
          <dl className="detail-list">
            <div>
              <dt>{t('auth.signup.departmentLabel')}</dt>
              <dd>{profile.department ?? '—'}</dd>
            </div>
            <div>
              <dt>{t('auth.signup.designationLabel')}</dt>
              <dd>{profile.designation ?? '—'}</dd>
            </div>
            <div>
              <dt>{t('profile.jurisdictionDistrictLabel')}</dt>
              <dd>{profile.primary_district ?? t('officialDashboard.showingEveryDistrict')}</dd>
            </div>
            {address && (
              <div>
                <dt>{t('profile.jurisdictionStateLabel')}</dt>
                <dd>{address.state}</dd>
              </div>
            )}
          </dl>
        </Card>
      )}
    </div>
  )
}
