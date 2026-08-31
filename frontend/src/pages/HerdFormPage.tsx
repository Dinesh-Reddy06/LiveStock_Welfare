import { type FormEvent, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import Card from '../components/Card'
import Icon from '../components/Icon'
import type { AnimalType, Herd, HerdInput, LocationOption } from '../types'

const ANIMAL_TYPES: AnimalType[] = ['CATTLE', 'BUFFALO', 'GOAT', 'SHEEP', 'POULTRY', 'OTHER']

export default function HerdFormPage() {
  const { t } = useTranslation()
  const { herdId } = useParams<{ herdId?: string }>()
  const isEditing = Boolean(herdId)
  const navigate = useNavigate()

  const [locations, setLocations] = useState<LocationOption[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [animalType, setAnimalType] = useState<AnimalType>('CATTLE')
  const [locationId, setLocationId] = useState('')
  const [herdName, setHerdName] = useState('')
  const [totalCount, setTotalCount] = useState(1)

  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const locationList = await apiClient.get<LocationOption[]>('/reference/locations')
        if (cancelled) return
        setLocations(locationList)

        if (herdId) {
          const herd = await apiClient.get<Herd>(`/herds/${herdId}`)
          if (cancelled) return
          setAnimalType(herd.animal_type)
          setLocationId(herd.location_id)
          setHerdName(herd.herd_name ?? '')
          setTotalCount(herd.total_count)
        } else if (locationList.length > 0) {
          setLocationId(locationList[0].id)
        }
      } catch {
        if (!cancelled) setLoadError(t('herdForm.loadError'))
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [herdId, t])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)

    if (!locationId) {
      setFormError(t('herdForm.selectLocationError'))
      return
    }
    if (totalCount < 1) {
      setFormError(t('herdForm.minCountError'))
      return
    }

    const payload: HerdInput = {
      animal_type: animalType,
      location_id: locationId,
      herd_name: herdName.trim() || null,
      total_count: totalCount,
    }

    setSubmitting(true)
    try {
      if (isEditing && herdId) {
        await apiClient.put(`/herds/${herdId}`, payload)
      } else {
        await apiClient.post('/herds', payload)
      }
      navigate('/herds')
    } catch (err) {
      const message = err instanceof ApiError ? String(err.detail ?? err.message) : t('herdForm.saveFailed')
      setFormError(message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="page page-narrow">
      <p className="page-footnote">
        <Link to="/herds" className="icon-link">
          <Icon name="arrowLeft" size={15} />
          {t('herdForm.backToHerds')}
        </Link>
      </p>
      <h1>{isEditing ? t('herdForm.editHeading') : t('herdForm.addHeading')}</h1>

      <Card>
        {loading && <p className="loading-text">{t('common.loading')}</p>}
        {loadError && <Alert variant="error">{loadError}</Alert>}

        {!loading && !loadError && (
          <form onSubmit={handleSubmit} className="form">
            <label>
              {t('herdForm.animalType')}
              <select value={animalType} onChange={(e) => setAnimalType(e.target.value as AnimalType)}>
                {ANIMAL_TYPES.map((type) => (
                  <option key={type} value={type}>
                    {t(`animalType.${type}`)}
                  </option>
                ))}
              </select>
            </label>

            <label>
              {t('herdForm.herdNameOptional')}
              <input
                value={herdName}
                onChange={(e) => setHerdName(e.target.value)}
                placeholder={t('herdForm.herdNamePlaceholder')}
              />
            </label>

            <div className="form-row">
              <label>
                {t('herdForm.totalCount')}
                <input
                  type="number"
                  min={1}
                  value={totalCount}
                  onChange={(e) => setTotalCount(Number(e.target.value))}
                  required
                />
              </label>

              <label>
                {t('herdForm.location')}
                <select value={locationId} onChange={(e) => setLocationId(e.target.value)}>
                  {locations.map((loc) => (
                    <option key={loc.id} value={loc.id}>
                      {loc.village}, {loc.district}, {loc.state}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {formError && <Alert variant="error">{formError}</Alert>}

            <div className="form-actions">
              <button type="submit" disabled={submitting}>
                {submitting ? t('common.saving') : isEditing ? t('common.saveChanges') : t('herdForm.addHerd')}
              </button>
              <Link to="/herds" className="button-secondary">
                {t('common.cancel')}
              </Link>
            </div>
          </form>
        )}
      </Card>
    </div>
  )
}
