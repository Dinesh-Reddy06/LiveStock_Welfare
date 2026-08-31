import { type FormEvent, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import AddressFields, { addressFromLocation, emptyAddress, isAddressComplete } from '../components/AddressFields'
import Card from '../components/Card'
import Icon from '../components/Icon'
import { useAuth } from '../context/AuthContext'
import type { Address, AnimalType, Herd, HerdInput } from '../types'

const ANIMAL_TYPES: AnimalType[] = ['CATTLE', 'BUFFALO', 'GOAT', 'SHEEP', 'POULTRY', 'OTHER']

export default function HerdFormPage() {
  const { t } = useTranslation()
  const { profile } = useAuth()
  const { herdId } = useParams<{ herdId?: string }>()
  const isEditing = Boolean(herdId)
  const navigate = useNavigate()

  const [loading, setLoading] = useState(Boolean(herdId))
  const [loadError, setLoadError] = useState<string | null>(null)

  const [animalType, setAnimalType] = useState<AnimalType>('CATTLE')
  // req #5 (herds follow the same pattern as animals): free-text, editable,
  // prefilled from the farmer's own profile address for a new herd.
  const [address, setAddress] = useState<Address>(emptyAddress())
  const [herdName, setHerdName] = useState('')
  const [totalCount, setTotalCount] = useState(1)

  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  useEffect(() => {
    if (!herdId) {
      if (profile?.address) setAddress(addressFromLocation(profile.address))
      return
    }
    let cancelled = false
    async function load() {
      try {
        const herd = await apiClient.get<Herd>(`/herds/${herdId}`)
        if (cancelled) return
        setAnimalType(herd.animal_type)
        setAddress(addressFromLocation(herd.address))
        setHerdName(herd.herd_name ?? '')
        setTotalCount(herd.total_count)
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
  }, [herdId, profile, t])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)

    if (!isAddressComplete(address)) {
      setFormError(t('auth.signup.addressRequired'))
      return
    }
    if (totalCount < 1) {
      setFormError(t('herdForm.minCountError'))
      return
    }

    const payload: HerdInput = {
      animal_type: animalType,
      address,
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

            <h2 className="section-heading" style={{ fontSize: '0.95rem' }}>
              {t('herdForm.location')}
            </h2>
            <AddressFields value={address} onChange={setAddress} />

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
