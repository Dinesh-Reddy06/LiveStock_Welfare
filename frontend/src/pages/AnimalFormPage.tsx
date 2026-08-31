import { type FormEvent, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import AddressFields, { addressFromLocation, emptyAddress, isAddressComplete } from '../components/AddressFields'
import Card from '../components/Card'
import Icon from '../components/Icon'
import { useAuth } from '../context/AuthContext'
import type { Address, Animal, AnimalInput, AnimalType } from '../types'

const ANIMAL_TYPES: AnimalType[] = ['CATTLE', 'BUFFALO', 'GOAT', 'SHEEP', 'POULTRY', 'OTHER']

export default function AnimalFormPage() {
  const { t } = useTranslation()
  const { profile } = useAuth()
  const { animalId } = useParams<{ animalId?: string }>()
  const isEditing = Boolean(animalId)
  const navigate = useNavigate()

  const [loading, setLoading] = useState(Boolean(animalId))
  const [loadError, setLoadError] = useState<string | null>(null)

  const [animalType, setAnimalType] = useState<AnimalType>('CATTLE')
  // req #5: the animal's own address — free-text Village/Block/District/
  // State, editable, and prefilled from the farmer's own profile address
  // when adding a new animal (never a dropdown of other users' addresses).
  const [address, setAddress] = useState<Address>(emptyAddress())
  const [nameOrTag, setNameOrTag] = useState('')
  const [dateOfBirth, setDateOfBirth] = useState('')
  const [approximateAge, setApproximateAge] = useState<string>('')

  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  useEffect(() => {
    if (!animalId) {
      // New animal: prefill from the farmer's own saved address, still
      // fully editable (e.g. the animal is actually kept somewhere else).
      if (profile?.address) setAddress(addressFromLocation(profile.address))
      return
    }
    let cancelled = false
    async function load() {
      try {
        const animal = await apiClient.get<Animal>(`/animals/${animalId}`)
        if (cancelled) return
        setAnimalType(animal.animal_type)
        setAddress(addressFromLocation(animal.address))
        setNameOrTag(animal.name_or_tag ?? '')
        setDateOfBirth(animal.date_of_birth ?? '')
        setApproximateAge(
          animal.approximate_age_years !== null ? String(animal.approximate_age_years) : '',
        )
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
  }, [animalId, profile, t])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setFormError(null)

    if (!isAddressComplete(address)) {
      setFormError(t('auth.signup.addressRequired'))
      return
    }
    if (dateOfBirth && approximateAge) {
      setFormError(t('animalForm.bothAgeFieldsError'))
      return
    }

    const payload: AnimalInput = {
      animal_type: animalType,
      address,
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

            <h2 className="section-heading" style={{ fontSize: '0.95rem' }}>
              {t('animalForm.location')}
            </h2>
            <AddressFields value={address} onChange={setAddress} />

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
