import { type FormEvent, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import Card from '../components/Card'
import Icon from '../components/Icon'
import MediaGallery from '../components/MediaGallery'
import MediaUploader from '../components/MediaUploader'
import SymptomSelector from '../components/SymptomSelector'
import { useAuth } from '../context/AuthContext'
import type { Animal, HealthReportResponse, Herd, LocationOption, MediaItem, Symptom } from '../types'
import { enqueueReport } from '../utils/offlineQueue'
import { useOnlineStatus } from '../utils/useOnlineStatus'

const ANIMAL_TYPES = ['CATTLE', 'BUFFALO', 'GOAT', 'SHEEP', 'POULTRY', 'OTHER'] as const
const CONDITION_TRENDS = ['UNKNOWN', 'STABLE', 'WORSENING', 'IMPROVING'] as const

// Matches the existing health_reports_check1 constraint: a report may
// reference a specific animal OR a herd, or neither — never both.
type LinkMode = 'NONE' | 'ANIMAL' | 'HERD'

// Phase 7, "smarter incident location": the farmer's saved profile location
// is a convenience default, not an assumption that every incident happens
// there (they may be temporarily elsewhere with the herd/animal). Choosing
// 'DIFFERENT' only ever affects THIS report's own location_id — it never
// writes back to the profile (see MyProfilePage.tsx / AuthContext.updateProfile,
// neither of which this component calls).
type LocationMode = 'SAVED' | 'DIFFERENT'

// A photo/video the farmer has picked but that isn't uploaded yet — there is
// no report row (and so no report_id) to attach it to until the report is
// actually created below. Reuses the existing MediaUploader/MediaGallery
// components as-is: MediaUploader's onUpload is repurposed to stage the file
// locally instead of calling the network immediately, and the staged list is
// rendered through MediaGallery via a local blob: preview URL so the farmer
// sees the same gallery UI before and after submission.
interface StagedMedia {
  id: string
  file: File
  previewUrl: string
  media_type: MediaItem['media_type']
}

export default function ReportHealthIssue() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { profile } = useAuth()
  const isOnline = useOnlineStatus()

  const [symptoms, setSymptoms] = useState<Symptom[]>([])
  const [locations, setLocations] = useState<LocationOption[]>([])
  const [animals, setAnimals] = useState<Animal[]>([])
  const [herds, setHerds] = useState<Herd[]>([])
  const [loadingReference, setLoadingReference] = useState(true)
  const [referenceError, setReferenceError] = useState<string | null>(null)

  const [animalType, setAnimalType] = useState<string>(ANIMAL_TYPES[0])
  const [affectedCount, setAffectedCount] = useState(1)
  const [deathCount, setDeathCount] = useState(0)
  const [locationId, setLocationId] = useState('')
  const [locationMode, setLocationMode] = useState<LocationMode>('DIFFERENT')
  const [selectedSymptomIds, setSelectedSymptomIds] = useState<string[]>([])
  const [conditionTrend, setConditionTrend] = useState<string>('UNKNOWN')
  const [description, setDescription] = useState('')

  // Optional link to an existing animal/herd record. Defaults to 'NONE',
  // which reproduces the exact request the backend already accepted before
  // this feature existed (animal_id: null, herd_id: null) — the previously
  // working report flow is unchanged for anyone who doesn't use this.
  const [linkMode, setLinkMode] = useState<LinkMode>('NONE')
  const [selectedAnimalId, setSelectedAnimalId] = useState('')
  const [selectedHerdId, setSelectedHerdId] = useState('')

  const [stagedMedia, setStagedMedia] = useState<StagedMedia[]>([])
  const nextStagedId = useRef(0)

  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  // Local-only staging: no network call, so this can never "fake" a
  // successful upload — nothing is attached anywhere until the real
  // POST /health-reports/{id}/media call after the report exists.
  async function stageFile(file: File) {
    const previewUrl = URL.createObjectURL(file)
    const media_type: StagedMedia['media_type'] = file.type.startsWith('video/') ? 'VIDEO' : 'IMAGE'
    nextStagedId.current += 1
    setStagedMedia((prev) => [...prev, { id: `staged-${nextStagedId.current}`, file, previewUrl, media_type }])
  }

  function removeStagedFile(id: string) {
    setStagedMedia((prev) => {
      const target = prev.find((item) => item.id === id)
      if (target) URL.revokeObjectURL(target.previewUrl)
      return prev.filter((item) => item.id !== id)
    })
  }

  // Revoke any still-outstanding local preview URLs if the farmer navigates
  // away without submitting, so they don't leak for the life of the tab.
  // Reads via a ref (rather than depending on stagedMedia) so this only ever
  // runs once, on unmount.
  const stagedMediaRef = useRef(stagedMedia)
  stagedMediaRef.current = stagedMedia
  useEffect(() => {
    return () => {
      stagedMediaRef.current.forEach((item) => URL.revokeObjectURL(item.previewUrl))
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const [symptomList, locationList, animalList, herdList] = await Promise.all([
          apiClient.get<Symptom[]>('/reference/symptoms'),
          apiClient.get<LocationOption[]>('/reference/locations'),
          apiClient.get<Animal[]>('/animals'),
          apiClient.get<Herd[]>('/herds'),
        ])
        if (cancelled) return
        setSymptoms(symptomList)
        setLocations(locationList)
        setAnimals(animalList)
        setHerds(herdList)
        // Default to the farmer's saved location (Option A) when they have
        // one on file and it's still a real, known location; otherwise fall
        // back to today's plain "pick from the list" behaviour.
        const savedLocationId = profile?.location_id
        if (savedLocationId && locationList.some((loc) => loc.id === savedLocationId)) {
          setLocationId(savedLocationId)
          setLocationMode('SAVED')
        } else if (locationList.length > 0) {
          setLocationId(locationList[0].id)
          setLocationMode('DIFFERENT')
        }
      } catch {
        if (!cancelled) {
          setReferenceError(t('report.errors.loadFailed'))
        }
      } finally {
        if (!cancelled) setLoadingReference(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [])

  function selectAnimal(animalId: string) {
    setSelectedAnimalId(animalId)
    // Convenience default only — the farmer can still change type/location
    // below if this report doesn't exactly match the animal's own record.
    const animal = animals.find((a) => a.id === animalId)
    if (animal) {
      setAnimalType(animal.animal_type)
      setLocationId(animal.location_id)
      setLocationMode('DIFFERENT') // show the exact location this picked, not just "saved"
    }
  }

  function selectHerd(herdId: string) {
    setSelectedHerdId(herdId)
    const herd = herds.find((h) => h.id === herdId)
    if (herd) {
      setAnimalType(herd.animal_type)
      setLocationId(herd.location_id)
      setLocationMode('DIFFERENT')
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)

    if (selectedSymptomIds.length === 0) {
      setFormError(t('report.errors.selectSymptom'))
      return
    }
    if (!locationId) {
      setFormError(t('report.errors.selectLocation'))
      return
    }
    if (deathCount > affectedCount) {
      setFormError(t('report.errors.deathsExceedAffected'))
      return
    }
    if (linkMode === 'ANIMAL' && !selectedAnimalId) {
      setFormError(t('report.errors.selectAnimal'))
      return
    }
    if (linkMode === 'HERD' && !selectedHerdId) {
      setFormError(t('report.errors.selectHerd'))
      return
    }

    const reportPayload = {
      animal_type: animalType,
      affected_count: affectedCount,
      death_count: deathCount,
      location_id: locationId,
      symptom_ids: selectedSymptomIds,
      condition_trend: conditionTrend,
      description: description || null,
      animal_id: linkMode === 'ANIMAL' ? selectedAnimalId : null,
      herd_id: linkMode === 'HERD' ? selectedHerdId : null,
    }

    // Genuinely offline: don't even attempt the network call (and its
    // eventual timeout) — queue immediately. There is no triage result to
    // show yet (triage is the backend's rule engine — never guessed on the
    // client), and photos/videos aren't queued (see offlineQueue.ts), so
    // this skips straight to the honest "saved, not yet submitted" outcome.
    if (!isOnline) {
      const locationLabel = locations.find((loc) => loc.id === locationId)
      const queued = enqueueReport(
        reportPayload,
        locationLabel ? `${locationLabel.village}, ${locationLabel.district}` : 'Unknown location',
      )
      stagedMedia.forEach((item) => URL.revokeObjectURL(item.previewUrl))
      navigate('/report/result', { state: { queued: true, localId: queued.localId } })
      return
    }

    setSubmitting(true)
    try {
      const result = await apiClient.post<HealthReportResponse>('/health-reports', reportPayload)

      // The report itself is now safely created — attaching photos/videos
      // is a best-effort follow-up step, never a reason to lose or hide a
      // successful submission. Upload one at a time (matches MediaUploader's
      // own single-file-at-a-time model) and never invent a media reference
      // for a file that didn't actually upload.
      const failedUploads: string[] = []
      for (const staged of stagedMedia) {
        try {
          await apiClient.uploadFile(`/health-reports/${result.id}/media`, staged.file)
        } catch {
          failedUploads.push(staged.file.name)
        }
      }
      stagedMedia.forEach((item) => URL.revokeObjectURL(item.previewUrl))

      navigate('/report/result', {
        state: {
          result,
          mediaUploadErrors: failedUploads.length > 0 ? failedUploads : undefined,
        },
      })
    } catch (err) {
      // A real ApiError means the network worked and the server responded
      // (e.g. a genuine validation problem) — that's an error to fix now,
      // not something offline-queuing helps with. Anything else (a raw
      // fetch failure) means the request never reached the server at
      // all — connectivity dropped between the online check above and
      // this submit, so fall back to the same queue path.
      if (!(err instanceof ApiError)) {
        const locationLabel = locations.find((loc) => loc.id === locationId)
        const queued = enqueueReport(
          reportPayload,
          locationLabel ? `${locationLabel.village}, ${locationLabel.district}` : 'Unknown location',
        )
        stagedMedia.forEach((item) => URL.revokeObjectURL(item.previewUrl))
        navigate('/report/result', { state: { queued: true, localId: queued.localId } })
        return
      }
      setFormError(String(err.detail ?? err.message))
    } finally {
      setSubmitting(false)
    }
  }

  if (loadingReference) return <p className="loading-text">Loading form…</p>
  if (referenceError) return <Alert variant="error">{referenceError}</Alert>

  // Trust profile.location_id itself for whether "use my saved location" is
  // offered at all — the match against the fetched `locations` list below
  // is only used to show a friendly label, never to hide the option.
  const hasSavedLocation = Boolean(profile?.location_id)
  const savedLocationOption = profile?.location_id
    ? locations.find((loc) => loc.id === profile.location_id)
    : undefined
  const savedLocationLabel = savedLocationOption
    ? `${savedLocationOption.village}, ${savedLocationOption.district}, ${savedLocationOption.state}`
    : undefined

  return (
    <div className="page page-narrow">
      <div>
        <h1>{t('report.heading')}</h1>
        <p className="page-header-description">{t('report.subheading')}</p>
      </div>

      <form onSubmit={handleSubmit} className="form">
        {(animals.length > 0 || herds.length > 0) && (
          <Card className="form-section">
            <h2 className="section-heading">
              <Icon name="mapPin" size={17} />
              {t('report.linkSection.heading')}
            </h2>
            <p className="section-hint">{t('report.linkSection.hint')}</p>
            <div className="radio-group">
              <label className={`radio-chip${linkMode === 'NONE' ? ' radio-chip-selected' : ''}`}>
                <input
                  type="radio"
                  name="linkMode"
                  checked={linkMode === 'NONE'}
                  onChange={() => setLinkMode('NONE')}
                />
                {t('report.linkSection.notLinked')}
              </label>
              {animals.length > 0 && (
                <label className={`radio-chip${linkMode === 'ANIMAL' ? ' radio-chip-selected' : ''}`}>
                  <input
                    type="radio"
                    name="linkMode"
                    checked={linkMode === 'ANIMAL'}
                    onChange={() => setLinkMode('ANIMAL')}
                  />
                  {t('report.linkSection.specificAnimal')}
                </label>
              )}
              {herds.length > 0 && (
                <label className={`radio-chip${linkMode === 'HERD' ? ' radio-chip-selected' : ''}`}>
                  <input
                    type="radio"
                    name="linkMode"
                    checked={linkMode === 'HERD'}
                    onChange={() => setLinkMode('HERD')}
                  />
                  {t('report.linkSection.wholeHerd')}
                </label>
              )}
            </div>

            {linkMode === 'ANIMAL' && (
              <label>
                {t('report.linkSection.whichAnimal')}
                <select value={selectedAnimalId} onChange={(e) => selectAnimal(e.target.value)}>
                  <option value="">{t('report.linkSection.selectAnimal')}</option>
                  {animals.map((animal) => (
                    <option key={animal.id} value={animal.id}>
                      {animal.name_or_tag || animal.animal_type} ({animal.animal_type})
                    </option>
                  ))}
                </select>
              </label>
            )}

            {linkMode === 'HERD' && (
              <label>
                {t('report.linkSection.whichHerd')}
                <select value={selectedHerdId} onChange={(e) => selectHerd(e.target.value)}>
                  <option value="">{t('report.linkSection.selectHerd')}</option>
                  {herds.map((herd) => (
                    <option key={herd.id} value={herd.id}>
                      {herd.herd_name || herd.animal_type} ({herd.total_count} animals)
                    </option>
                  ))}
                </select>
              </label>
            )}
          </Card>
        )}

        <Card className="form-section">
          <h2 className="section-heading">
            <Icon name="animal" size={17} />
            {t('report.affectedSection.heading')}
          </h2>
          <div className="form-row">
            <label>
              {t('report.affectedSection.animalType')}
              <select value={animalType} onChange={(e) => setAnimalType(e.target.value)}>
                {ANIMAL_TYPES.map((type) => (
                  <option key={type} value={type}>
                    {type}
                  </option>
                ))}
              </select>
            </label>

            <div className="location-field">
              <span className="form-label-text">{t('report.affectedSection.location')}</span>

              {/* Always shown, regardless of how many locations exist or
                  whether a saved location is set — the choice itself must
                  never silently disappear. "Use my saved location" is
                  simply disabled (with an explanation) until the farmer has
                  one on file; see MyProfilePage.tsx. */}
              <div className="radio-group">
                <label
                  className={`radio-chip${locationMode === 'SAVED' ? ' radio-chip-selected' : ''}${
                    !hasSavedLocation ? ' radio-chip-disabled' : ''
                  }`}
                >
                  <input
                    type="radio"
                    name="locationMode"
                    checked={locationMode === 'SAVED'}
                    disabled={!hasSavedLocation}
                    onChange={() => {
                      if (!profile?.location_id) return
                      setLocationMode('SAVED')
                      setLocationId(profile.location_id)
                    }}
                  />
                  {t('report.affectedSection.useSavedLocation')}
                </label>
                <label className={`radio-chip${locationMode === 'DIFFERENT' ? ' radio-chip-selected' : ''}`}>
                  <input
                    type="radio"
                    name="locationMode"
                    checked={locationMode === 'DIFFERENT'}
                    onChange={() => setLocationMode('DIFFERENT')}
                  />
                  {t('report.affectedSection.differentLocation')}
                </label>
              </div>

              {!hasSavedLocation && (
                <p className="section-hint">
                  {t('report.affectedSection.noSavedLocation')}{' '}
                  <Link to="/profile">{t('report.affectedSection.setOneOnProfile')}</Link>{' '}
                  {t('report.affectedSection.toUseNextTime')}
                </p>
              )}

              {(!hasSavedLocation || locationMode === 'DIFFERENT') && (
                <select value={locationId} onChange={(e) => setLocationId(e.target.value)}>
                  {locations.map((loc) => (
                    <option key={loc.id} value={loc.id}>
                      {loc.village}, {loc.district}, {loc.state}
                    </option>
                  ))}
                </select>
              )}

              {hasSavedLocation && locationMode === 'SAVED' && (
                <p className="section-hint">
                  {savedLocationLabel ? t('report.affectedSection.usingLocation', { location: savedLocationLabel }) : ''}
                  {t('report.affectedSection.locationNoteEnd')}
                </p>
              )}
            </div>
          </div>

          <div className="form-row">
            <label>
              {t('report.affectedSection.affectedCount')}
              <input
                type="number"
                min={1}
                value={affectedCount}
                onChange={(e) => setAffectedCount(Number(e.target.value))}
                required
              />
            </label>

            <label>
              {t('report.affectedSection.deathCount')}
              <input
                type="number"
                min={0}
                value={deathCount}
                onChange={(e) => setDeathCount(Number(e.target.value))}
              />
            </label>
          </div>
        </Card>

        <Card className="form-section">
          <h2 className="section-heading">
            <Icon name="activity" size={17} />
            {t('report.symptomsSection.heading')}
          </h2>
          <SymptomSelector
            symptoms={symptoms}
            selectedIds={selectedSymptomIds}
            onChange={setSelectedSymptomIds}
          />
        </Card>

        <Card className="form-section">
          <h2 className="section-heading">
            <Icon name="camera" size={17} />
            {t('report.mediaSection.heading')}
          </h2>
          {isOnline ? (
            <>
              <p className="section-hint">{t('report.mediaSection.hint')}</p>
              <MediaGallery
                media={stagedMedia.map((item) => ({
                  id: item.id,
                  media_type: item.media_type,
                  url: item.previewUrl,
                  uploaded_at: '',
                }))}
                onDelete={removeStagedFile}
              />
              <MediaUploader onUpload={stageFile} />
            </>
          ) : (
            <p className="section-hint">{t('report.mediaSection.offlineHint')}</p>
          )}
        </Card>

        <Card className="form-section">
          <h2 className="section-heading">
            <Icon name="report" size={17} />
            {t('report.notesSection.heading')}
          </h2>
          <label>
            {t('report.notesSection.conditionTrend')}
            <select value={conditionTrend} onChange={(e) => setConditionTrend(e.target.value)}>
              {CONDITION_TRENDS.map((trend) => (
                <option key={trend} value={trend}>
                  {trend}
                </option>
              ))}
            </select>
          </label>

          <label>
            {t('report.notesSection.additionalDetails')}
            <textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={3} />
          </label>
        </Card>

        {!isOnline && <Alert variant="info">{t('report.offlineBanner')}</Alert>}

        {formError && <Alert variant="error">{formError}</Alert>}

        <button type="submit" disabled={submitting} className="submit-report-button">
          {submitting ? t('report.submittingButton') : isOnline ? t('report.submitButton') : t('report.saveOfflineButton')}
        </button>
      </form>
    </div>
  )
}
