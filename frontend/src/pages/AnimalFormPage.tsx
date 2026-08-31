import { type FormEvent, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import Card from '../components/Card'
import Icon from '../components/Icon'
import type { Animal, AnimalInput, AnimalType, LocationOption } from '../types'

const ANIMAL_TYPES: AnimalType[] = ['CATTLE', 'BUFFALO', 'GOAT', 'SHEEP', 'POULTRY', 'OTHER']

export default function AnimalFormPage() {
  const { t } = useTranslation()
  const { animalId } = useParams<{ animalId?: string }>()
  const isEditing = Boolean(animalId)
  const navigate = useNavigate()

  const [locations, setLocations] = useState<LocationOption[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [animalType, setAnimalType] = useState<AnimalType>('CATTLE')
  const [locationId, setLocationId] = useState('')
  const [nameOrTag, setNameOrTag] = useState('')
  const [dateOfBirth, setDateOfBirth] = useState('')
  const [approximateAge, setApproximateAge] = useState<string>('')

  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const locationList = await apiClient.get<LocationOption[]>('/reference/locations')
        if (cancelled) return
        setLocations(locationList)

        if (animalId) {
          const animal = await apiClient.get<Animal>(`/animals/${animalId}`)
          if (cancelled) return
          setAnimalType(animal.animal_type)
          setLocationId(animal.location_id)
          setNameOrTag(animal.name_or_tag ?? '')
          setDateOfBirth(animal.date_of_birth ?? '')
          setApproximateAge(
            animal.approximate_age_years !== null ? String(animal.approximate_age_years) : '',
          )
        } else if (locationList.length > 0) {
          setLocationId(locationList[0].id)
        }
      } catch {
        if (!cancelled) setLoadError(t('animalForm.loadError'))
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [animalId, t])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)

    if (!locationId) {
      setFormError(t('animalForm.selectLocationError'))
      return
    }
    if (dateOfBirth && approximateAge) {
      setFormError(t('animalForm.bothAgeFieldsError'))
      return
    }

    const payload: AnimalInput = {
      animal_type: animalType,
      location_id: locationId,
      name_or_tag: nameOrTag.trim() || null,
      date_of_birth: dateOfBirth || null,
      approximate_age_years: approximateAge ? Number(approximateAge) : null,
    }

    setSubmitting(true)
    try {
      if (isEditing && animalId) {
        await apiClient.put(`/animals/${animalId}`, payload)
      } else {
        await apiClient.post('/animals', payload)
      }
      navigate('/animals')
    } catch (err) {
      const message = err instanceof ApiError ? String(err.detail ?? err.message) : t('animalForm.saveFailed')
      setFormError(message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="page page-narrow">
      <p className="page-footnote">
        <Link to="/animals" className="icon-link">
          <Icon name="arrowLeft" size={15} />
          {t('animalForm.backToAnimals')}
        </Link>
      </p>
      <h1>{isEditing ? t('animalForm.editHeading') : t('animalForm.addHeading')}</h1>

      <Card>
        {loading && <p className="loading-text">{t('common.loading')}</p>}
        {loadError && <Alert variant="error">{loadError}</Alert>}

        {!loading && !loadError && (
          <form onSubmit={handleSubmit} className="form">
            <label>
              {t('animalForm.animalType')}
              <select value={animalType} onChange={(e) => setAnimalType(e.target.value as AnimalType)}>
                {ANIMAL_TYPES.map((type) => (
                  <option key={type} value={type}>
                    {t(`animalType.${type}`)}
                  </option>
                ))}
              </select>
            </label>

            <label>
              {t('animalForm.tagNameOptional')}
              <input
                value={nameOrTag}
                onChange={(e) => setNameOrTag(e.target.value)}
                placeholder={t('animalForm.tagNamePlaceholder')}
              />
            </label>

            <label>
              {t('animalForm.location')}
              <select value={locationId} onChange={(e) => setLocationId(e.target.value)}>
                {locations.map((loc) => (
                  <option key={loc.id} value={loc.id}>
                    {loc.village}, {loc.district}, {loc.state}
                  </option>
                ))}
              </select>
            </label>

            <div className="form-row">
              <label>
                {t('animalForm.dateOfBirth')}
                <input
                  type="date"
                  value={dateOfBirth}
                  onChange={(e) => {
                    setDateOfBirth(e.target.value)
                    if (e.target.value) setApproximateAge('')
                  }}
                />
              </label>

              <label>
                {t('animalForm.approximateAge')}
                <input
                  type="number"
                  min={0}
                  value={approximateAge}
                  onChange={(e) => {
                    setApproximateAge(e.target.value)
                    if (e.target.value) setDateOfBirth('')
                  }}
                />
              </label>
            </div>

            {formError && <Alert variant="error">{formError}</Alert>}

            <div className="form-actions">
              <button type="submit" disabled={submitting}>
                {submitting ? t('common.saving') : isEditing ? t('common.saveChanges') : t('animalForm.addAnimal')}
              </button>
              <Link to="/animals" className="button-secondary">
                {t('common.cancel')}
              </Link>
            </div>
          </form>
        )}
      </Card>
    </div>
  )
}
