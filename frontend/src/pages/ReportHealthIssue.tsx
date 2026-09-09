import { type FormEvent, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import { useAnimals, useHerds, useSubmitReport, useSymptoms } from '../api/hooks'
import Alert from '../components/Alert'
import AddressFields, { addressFromLocation, emptyAddress, isAddressComplete } from '../components/AddressFields'
import Card from '../components/Card'
import Icon from '../components/Icon'
import MediaGallery from '../components/MediaGallery'
import MediaUploader from '../components/MediaUploader'
import SymptomSelector from '../components/SymptomSelector'
import { useAuth } from '../context/AuthContext'
import type { Address, MediaItem } from '../types'
import { enqueueReport } from '../utils/offlineQueue'
import { useOnlineStatus } from '../utils/useOnlineStatus'

const ANIMAL_TYPES = ['CATTLE', 'BUFFALO', 'GOAT', 'SHEEP', 'POULTRY', 'OTHER'] as const
const CONDITION_TRENDS = ['UNKNOWN', 'STABLE', 'WORSENING', 'IMPROVING'] as const

// Matches the existing health_reports_check1 constraint: a report may
// reference a specific animal OR a herd, or neither — never both.
type LinkMode = 'NONE' | 'ANIMAL' | 'HERD'

// Requirements Lock V2 section 3/6: the farmer's saved profile address is a
// convenience default, not an assumption that every incident happens there
// (they may be temporarily elsewhere with the herd/animal). "Use my saved
// address" simply copies today's profile address value into this report's
// own free-text address fields; choosing 'DIFFERENT' (or editing further)
// only ever affects THIS report's own address — it never writes back to the
// profile (see MyProfilePage.tsx / AuthContext.updateProfile, neither of
// which this component calls), and a later change to the profile address
// never touches this or any other already-submitted report.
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

  // Three cached queries instead of one blocking Promise.all: the symptom
  // reference list barely ever changes (24h staleTime), and the animal/herd
  // lists are usually already cached from the dashboard or list pages — so
  // opening this form after using the app costs zero or one request instead
  // of three, every time.
  const symptomsQuery = useSymptoms()
  const animalsQuery = useAnimals()
  const herdsQuery = useHerds()
  const submitReport = useSubmitReport()

  const symptoms = symptomsQuery.data ?? []
  const animals = animalsQuery.data ?? []
  const herds = herdsQuery.data ?? []
  const loadingReference = symptomsQuery.isPending || animalsQuery.isPending || herdsQuery.isPending
  const referenceError =
    symptomsQuery.isError || animalsQuery.isError || herdsQuery.isError
      ? t('report.errors.loadFailed')
      : null

  const [animalType, setAnimalType] = useState<string>(ANIMAL_TYPES[0])
  const [affectedCount, setAffectedCount] = useState(1)
  const [deathCount, setDeathCount] = useState(0)
  // req #3/#6: this report's own incident address — free-text, independent
  // of the farmer's profile address (never a dropdown of other users'
  // saved addresses).
  const [address, setAddress] = useState<Address>(emptyAddress())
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

  const submitting = submitReport.isPending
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

  // Default to the farmer's saved address when they have one on file;
  // otherwise start from a blank, freely-editable address. Runs once the
  // profile is known — the reference data above no longer gates it.
  useEffect(() => {
    if (profile?.address) {
      // Carry the farmer's own farm pin across as the incident's starting
      // coordinate, not just the village text. A report filed from home is
      // the common case, and the farm pin is far more precise than anything
      // that could be geocoded from the address afterwards. The farmer can
      // still move it — see the "somewhere else" branch below.
      setAddress(
        addressFromLocation(profile.address, {
          latitude: profile.latitude,
          longitude: profile.longitude,
        }),
      )
      setLocationMode('SAVED')
    } else {
      setLocationMode('DIFFERENT')
    }
  }, [profile])

  function selectAnimal(animalId: string) {
    setSelectedAnimalId(animalId)
    // Convenience default only — the farmer can still change type/address
    // below if this report doesn't exactly match the animal's own record.
    const animal = animals.find((a) => a.id === animalId)
    if (animal) {
      setAnimalType(animal.animal_type)
      setAddress(addressFromLocation(animal.address))
      setLocationMode('DIFFERENT') // show the exact address this picked, not just "saved"
    }
  }

  function selectHerd(herdId: string) {
    setSelectedHerdId(herdId)
    const herd = herds.find((h) => h.id === herdId)
    if (herd) {
      setAnimalType(herd.animal_type)
      setAddress(addressFromLocation(herd.address))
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
    if (!isAddressComplete(address)) {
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
      address,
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
      const queued = enqueueReport(reportPayload, `${address.village}, ${address.district}`)
      stagedMedia.forEach((item) => URL.revokeObjectURL(item.previewUrl))
      navigate('/report/result', { state: { queued: true, localId: queued.localId } })
      return
    }

    try {
      // Invalidates the farmer's report list and dashboard counts on success.
      const result = await submitReport.mutateAsync(reportPayload)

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
        const queued = enqueueReport(reportPayload, `${address.village}, ${address.district}`)
        stagedMedia.forEach((item) => URL.revokeObjectURL(item.previewUrl))
        navigate('/report/result', { state: { queued: true, localId: queued.localId } })
        return
      }
      setFormError(String(err.detail ?? err.message))
    }
  }

  if (loadingReference) return <p className="loading-text">Loading form…</p>
  if (referenceError) return <Alert variant="error">{referenceError}</Alert>

  const hasSavedLocation = Boolean(profile?.address)
  const savedLocationLabel = profile?.address
    ? `${profile.address.village}, ${profile.address.district}, ${profile.address.state}`
    : undefined

  return (
    <div className="page page-narrow farmer-report-page">
      <div>
        <h1>{t('report.heading')}</h1>
        <p className="page-header-description">{t('report.subheading')}</p>
      </div>

      <form onSubmit={handleSubmit} className="form farmer-report-form">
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

          </div>

          <div className="location-field">
            <span className="form-label-text">{t('report.affectedSection.location')}</span>

            {/* Always shown, regardless of whether a saved address is set —
                the choice itself must never silently disappear. "Use my
                saved address" is simply disabled (with an explanation)
                until the farmer has one on file; see MyProfilePage.tsx.
                Neither option is ever a dropdown of other users' addresses
                (Requirements Lock V2 section 19) — "different" is always a
                free-text address the farmer types in themselves. */}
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
                    if (!profile?.address) return
                    setLocationMode('SAVED')
                    setAddress(
                      addressFromLocation(profile.address, {
                        latitude: profile.latitude,
                        longitude: profile.longitude,
                      }),
                    )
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
              <AddressFields
                value={address}
                onChange={setAddress}
                // This pin is the INCIDENT site. It is stored on the report
                // itself, and it — not the reporter's registered address —
                // is what routes the case to a professional.
                pickerLabel={t('locationPicker.incidentLabel')}
                pickerHint={t('locationPicker.incidentHint')}
              />
            )}

            {hasSavedLocation && locationMode === 'SAVED' && (
              <p className="section-hint">
                {savedLocationLabel ? t('report.affectedSection.usingLocation', { location: savedLocationLabel }) : ''}
                {t('report.affectedSection.locationNoteEnd')}
              </p>
            )}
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
