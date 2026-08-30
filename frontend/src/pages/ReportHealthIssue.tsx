import { type FormEvent, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import Card from '../components/Card'
import Icon from '../components/Icon'
import SymptomSelector from '../components/SymptomSelector'
import type { Animal, HealthReportResponse, Herd, LocationOption, Symptom } from '../types'

const ANIMAL_TYPES = ['CATTLE', 'BUFFALO', 'GOAT', 'SHEEP', 'POULTRY', 'OTHER'] as const
const CONDITION_TRENDS = ['UNKNOWN', 'STABLE', 'WORSENING', 'IMPROVING'] as const

// Matches the existing health_reports_check1 constraint: a report may
// reference a specific animal OR a herd, or neither — never both.
type LinkMode = 'NONE' | 'ANIMAL' | 'HERD'

export default function ReportHealthIssue() {
  const navigate = useNavigate()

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

  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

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
        if (locationList.length > 0) setLocationId(locationList[0].id)
      } catch {
        if (!cancelled) {
          setReferenceError('Could not load the form. Please check your connection and reload the page.')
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
    }
  }

  function selectHerd(herdId: string) {
    setSelectedHerdId(herdId)
    const herd = herds.find((h) => h.id === herdId)
    if (herd) {
      setAnimalType(herd.animal_type)
      setLocationId(herd.location_id)
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)

    if (selectedSymptomIds.length === 0) {
      setFormError('Please select at least one symptom.')
      return
    }
    if (!locationId) {
      setFormError('Please select a location.')
      return
    }
    if (deathCount > affectedCount) {
      setFormError('Deaths cannot exceed the number of animals affected.')
      return
    }
    if (linkMode === 'ANIMAL' && !selectedAnimalId) {
      setFormError('Please select which animal this report is about.')
      return
    }
    if (linkMode === 'HERD' && !selectedHerdId) {
      setFormError('Please select which herd this report is about.')
      return
    }

    setSubmitting(true)
    try {
      const result = await apiClient.post<HealthReportResponse>('/health-reports', {
        animal_type: animalType,
        affected_count: affectedCount,
        death_count: deathCount,
        location_id: locationId,
        symptom_ids: selectedSymptomIds,
        condition_trend: conditionTrend,
        description: description || null,
        animal_id: linkMode === 'ANIMAL' ? selectedAnimalId : null,
        herd_id: linkMode === 'HERD' ? selectedHerdId : null,
      })
      navigate('/report/result', { state: { result } })
    } catch (err) {
      const message =
        err instanceof ApiError ? String(err.detail ?? err.message) : 'Could not submit the report.'
      setFormError(message)
    } finally {
      setSubmitting(false)
    }
  }

  if (loadingReference) return <p className="loading-text">Loading form…</p>
  if (referenceError) return <Alert variant="error">{referenceError}</Alert>

  return (
    <div className="page page-narrow">
      <div>
        <h1>Report a health issue</h1>
        <p className="page-header-description">
          A few quick details get you an instant, explainable triage result.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="form">
        {(animals.length > 0 || herds.length > 0) && (
          <Card className="form-section">
            <h2 className="section-heading">
              <Icon name="mapPin" size={17} />
              What is this report about?
            </h2>
            <p className="section-hint">Optional — link this report to one of your existing records.</p>
            <div className="radio-group">
              <label className={`radio-chip${linkMode === 'NONE' ? ' radio-chip-selected' : ''}`}>
                <input
                  type="radio"
                  name="linkMode"
                  checked={linkMode === 'NONE'}
                  onChange={() => setLinkMode('NONE')}
                />
                Not linked
              </label>
              {animals.length > 0 && (
                <label className={`radio-chip${linkMode === 'ANIMAL' ? ' radio-chip-selected' : ''}`}>
                  <input
                    type="radio"
                    name="linkMode"
                    checked={linkMode === 'ANIMAL'}
                    onChange={() => setLinkMode('ANIMAL')}
                  />
                  A specific animal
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
                  A whole herd
                </label>
              )}
            </div>

            {linkMode === 'ANIMAL' && (
              <label>
                Which animal?
                <select value={selectedAnimalId} onChange={(e) => selectAnimal(e.target.value)}>
                  <option value="">Select an animal…</option>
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
                Which herd?
                <select value={selectedHerdId} onChange={(e) => selectHerd(e.target.value)}>
                  <option value="">Select a herd…</option>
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
            Affected animals
          </h2>
          <div className="form-row">
            <label>
              Animal type
              <select value={animalType} onChange={(e) => setAnimalType(e.target.value)}>
                {ANIMAL_TYPES.map((type) => (
                  <option key={type} value={type}>
                    {type}
                  </option>
                ))}
              </select>
            </label>

            <label>
              Location
              <select value={locationId} onChange={(e) => setLocationId(e.target.value)}>
                {locations.map((loc) => (
                  <option key={loc.id} value={loc.id}>
                    {loc.village}, {loc.district}, {loc.state}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="form-row">
            <label>
              Number of animals affected
              <input
                type="number"
                min={1}
                value={affectedCount}
                onChange={(e) => setAffectedCount(Number(e.target.value))}
                required
              />
            </label>

            <label>
              Number of deaths (if any)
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
            Symptoms observed
          </h2>
          <SymptomSelector
            symptoms={symptoms}
            selectedIds={selectedSymptomIds}
            onChange={setSelectedSymptomIds}
          />
        </Card>

        <Card className="form-section">
          <h2 className="section-heading">
            <Icon name="report" size={17} />
            Progress &amp; notes
          </h2>
          <label>
            How is the condition changing?
            <select value={conditionTrend} onChange={(e) => setConditionTrend(e.target.value)}>
              {CONDITION_TRENDS.map((trend) => (
                <option key={trend} value={trend}>
                  {trend}
                </option>
              ))}
            </select>
          </label>

          <label>
            Additional details (optional)
            <textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={3} />
          </label>
        </Card>

        {formError && <Alert variant="error">{formError}</Alert>}

        <button type="submit" disabled={submitting} className="submit-report-button">
          {submitting ? 'Submitting…' : 'Submit report'}
        </button>
      </form>
    </div>
  )
}
