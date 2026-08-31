import { type FormEvent, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import Card from '../components/Card'
import DistrictAssignmentCard from '../components/DistrictAssignmentCard'
import Icon from '../components/Icon'
import { useAuth } from '../context/AuthContext'
import type { LocationOption } from '../types'

// A farmer's saved location here is a CONVENIENCE default for the report
// form (Phase 7, "Option A: use saved location") — it is never assumed to be
// where every future incident happens. Changing the location of one health
// report never writes back to this profile value; see ReportHealthIssue.tsx's
// saved-vs-different-location toggle.
const _LOCATION_EDITABLE_ROLES = new Set(['FARMER'])

export default function MyProfilePage() {
  const { t } = useTranslation()
  const { profile, updateProfile } = useAuth()

  const [fullName, setFullName] = useState(profile?.full_name ?? '')
  const [preferredLanguage, setPreferredLanguage] = useState(profile?.preferred_language ?? 'en')
  const [phoneNumber, setPhoneNumber] = useState(profile?.phone_number ?? '')
  const [locationId, setLocationId] = useState(profile?.location_id ?? '')

  const [locations, setLocations] = useState<LocationOption[]>([])
  const [locationsError, setLocationsError] = useState<string | null>(null)
  const [locationsReloadKey, setLocationsReloadKey] = useState(0)
  const locationEditable = profile ? _LOCATION_EDITABLE_ROLES.has(profile.role) : false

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
    setLocationId(profile.location_id ?? '')
  }, [profile])

  useEffect(() => {
    if (!locationEditable) return
    let cancelled = false
    setLocationsError(null)
    apiClient
      .get<LocationOption[]>('/reference/locations')
      .then((list) => {
        if (!cancelled) setLocations(list)
      })
      .catch(() => {
        // Loading the location list is non-fatal to the rest of the profile
        // form (name/language/phone can still be saved), but it must never
        // fail silently — an empty dropdown with no explanation is
        // indistinguishable from "there are no locations yet", which is
        // wrong and undebuggable. Surface it and let the farmer retry.
        if (!cancelled) setLocationsError(t('profile.locationsLoadError'))
      })
    return () => {
      cancelled = true
    }
  }, [locationEditable, locationsReloadKey, t])

  if (!profile) return <p className="loading-text">{t('common.loading')}</p>

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)
    setSavedMessage(null)

    setSubmitting(true)
    try {
      await updateProfile({
        full_name: fullName.trim(),
        preferred_language: preferredLanguage,
        location_id: locationEditable ? locationId || null : profile ? profile.location_id : null,
        phone_number: phoneNumber.trim() || null,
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

          {locationEditable && (
            <>
              <label>
                {t('profile.savedLocation')}
                <select value={locationId} onChange={(e) => setLocationId(e.target.value)}>
                  <option value="">{t('common.notSet')}</option>
                  {locations.map((loc) => (
                    <option key={loc.id} value={loc.id}>
                      {loc.village}, {loc.district}, {loc.state}
                    </option>
                  ))}
                </select>
              </label>
              {locationsError ? (
                <p className="section-hint">
                  {locationsError}{' '}
                  <button
                    type="button"
                    className="link-button"
                    onClick={() => setLocationsReloadKey((key) => key + 1)}
                  >
                    {t('common.tryAgain')}
                  </button>
                </p>
              ) : (
                <p className="section-hint">{t('profile.locationHint')}</p>
              )}
            </>
          )}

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
