import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'

import { apiClient } from '../api/apiClient'
import Alert from '../components/Alert'
import { AnimalTypeBadge } from '../components/Badge'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import type { Animal } from '../types'

function describeAge(animal: Animal, t: TFunction): string {
  if (animal.date_of_birth) {
    const years = Math.floor(
      (Date.now() - new Date(animal.date_of_birth).getTime()) / (365.25 * 24 * 60 * 60 * 1000),
    )
    return years <= 0 ? t('animals.underOneYear') : t('animals.yearsFromDob', { count: years })
  }
  if (animal.approximate_age_years !== null) {
    return t('animals.yearsApprox', { count: animal.approximate_age_years })
  }
  return '—'
}

export default function AnimalsListPage() {
  const { t } = useTranslation()
  const [animals, setAnimals] = useState<Animal[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  async function load() {
    setLoading(true)
    setError(null)
    try {
      const animalList = await apiClient.get<Animal[]>('/animals')
      setAnimals(animalList)
    } catch {
      setError(t('animals.loadError'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // req #5: an animal's own address is carried directly on its record (no
  // directory of every location is fetched to look this up).
  function locationLabel(animal: Animal): string {
    return animal.address ? `${animal.address.village}, ${animal.address.district}` : '—'
  }

  async function handleDelete(animalId: string) {
    if (!window.confirm(t('animals.confirmDelete'))) return
    setDeletingId(animalId)
    try {
      await apiClient.delete(`/animals/${animalId}`)
      setAnimals((prev) => prev.filter((a) => a.id !== animalId))
    } catch {
      setError(t('animals.deleteFailed'))
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div className="page">
      <PageHeader
        title={t('animals.heading')}
        description={t('animals.description')}
        actionTo="/animals/new"
        actionLabel={t('animals.addAnimal')}
      />

      {loading && <p className="loading-text">{t('common.loading')}</p>}
      {error && <Alert variant="error">{error}</Alert>}

      {!loading && !error && animals.length === 0 && (
        <EmptyState
          icon="animal"
          title={t('animals.emptyTitle')}
          description={t('animals.emptyDescription')}
          actionTo="/animals/new"
          actionLabel={t('animals.addAnimal')}
        />
      )}

      {animals.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>{t('animals.tagName')}</th>
                <th>{t('animals.type')}</th>
                <th>{t('animals.age')}</th>
                <th>{t('animals.location')}</th>
                <th aria-label="Actions"></th>
              </tr>
            </thead>
            <tbody>
              {animals.map((animal) => (
                <tr key={animal.id}>
                  <td data-label={t('animals.tagName')}>{animal.name_or_tag || '—'}</td>
                  <td data-label={t('animals.type')}>
                    <AnimalTypeBadge type={animal.animal_type} />
                  </td>
                  <td data-label={t('animals.age')}>{describeAge(animal, t)}</td>
                  <td data-label={t('animals.location')}>{locationLabel(animal)}</td>
                  <td className="data-table-actions" data-label="Actions">
                    <Link to={`/animals/${animal.id}/history`} className="icon-link">
                      <Icon name="activity" size={15} />
                      {t('common.history')}
                    </Link>
                    <Link to={`/animals/${animal.id}/edit`} className="icon-link">
                      <Icon name="edit" size={15} />
                      {t('common.edit')}
                    </Link>
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => void handleDelete(animal.id)}
                      disabled={deletingId === animal.id}
                    >
                      <Icon name="trash" size={15} />
                      {deletingId === animal.id ? t('common.removing') : t('common.remove')}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <p className="page-footnote">
        <Link to="/herds">{t('animals.manageHerdsInstead')}</Link>
      </p>
    </div>
  )
}
