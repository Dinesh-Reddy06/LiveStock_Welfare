import { type FormEvent, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import AddressFields, { addressFromLocation, isAddressComplete } from '../components/AddressFields'
import Card from '../components/Card'
import DistrictAssignmentCard from '../components/DistrictAssignmentCard'
import Icon from '../components/Icon'
import { useAuth } from '../context/AuthContext'
import type { Address } from '../types'

export default function MyProfilePage() {
  const { t } = useTranslation()
  const { profile, updateProfile } = useAuth()

  const [fullName, setFullName] = useState(profile?.full_name ?? '')
  const [preferredLanguage, setPreferredLanguage] = useState(profile?.preferred_language ?? 'en')
  const [phoneNumber, setPhoneNumber] = useState(profile?.phone_number ?? '')
  // req #2: every role's own address is editable here, prefilled from what
  // was saved at signup — free-text, never a dropdown of other users'
  // addresses. Changing it only ever repoints this profile at a
  // different/new location row (see backend geo_service.get_or_create_location);
  // it never mutates or affects any existing report/animal/herd location.
  const [address, setAddress] = useState<Address>(addressFromLocation(profile?.address))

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
    setAddress(addressFromLocation(profile.address))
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
    if (!isAddressComplete(address)) {
      setFormError(t('auth.signup.addressRequired'))
      return
    }

    setSubmitting(true)
    try {
      await updateProfile({
        full_name: fullName.trim(),
        preferred_language: preferredLanguage,
        phone_number: phoneNumber.trim(),
        address,
      })
      setSavedMessage(t('profile.saveSuccess'))
    } catch (err) {
      const message = err instanceof ApiError ? String(err.detail ?? err.message) : t('profile.saveFailed')
      setFormError(message)
    } finally {
      setSubmitting(false)
    }
  }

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
            <select value={preferredLanguage} onChange={(e) => setPreferredLanguage(e.target.value)}>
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

          <h2 className="section-heading" style={{ fontSize: '0.95rem' }}>
            {t('profile.addressHeading')}
          </h2>
          <p className="section-hint">{t('profile.addressHint')}</p>
          <AddressFields value={address} onChange={setAddress} />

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

      {profile.role === 'VETERINARIAN' && (
        <DistrictAssignmentCard
          icon="mapPin"
          title={t('profile.vetServiceAreasTitle')}
          description={t('profile.vetServiceAreasDescription')}
          emptyHint={t('profile.vetServiceAreasEmptyHint')}
          getPath="/vet/service-areas"
          putPath="/vet/service-areas"
        />
      )}

      {profile.role === 'PARA_VET' && (
        <DistrictAssignmentCard
          icon="mapPin"
          title={t('profile.vetServiceAreasTitle')}
          description={t('profile.paraVetServiceAreasDescription')}
          emptyHint={t('profile.paraVetServiceAreasEmptyHint')}
          getPath="/para-vet/service-areas"
          putPath="/para-vet/service-areas"
        />
      )}

      {profile.role === 'OFFICIAL' && (
        <DistrictAssignmentCard
          icon="shield"
          title={t('profile.officialJurisdictionTitle')}
          description={t('profile.officialJurisdictionDescription')}
          emptyHint={t('profile.officialJurisdictionEmptyHint')}
          getPath="/official/jurisdictions"
          putPath="/official/jurisdictions"
        />
      )}
    </div>
  )
}
