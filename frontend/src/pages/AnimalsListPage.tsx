import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { apiClient } from '../api/apiClient'
import Alert from '../components/Alert'
import { AnimalTypeBadge } from '../components/Badge'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import type { Animal, LocationOption } from '../types'

function describeAge(animal: Animal): string {
  if (animal.date_of_birth) {
    const years = Math.floor(
      (Date.now() - new Date(animal.date_of_birth).getTime()) / (365.25 * 24 * 60 * 60 * 1000),
    )
    return years <= 0 ? 'Under 1 year' : `${years} yr${years === 1 ? '' : 's'} (from DOB)`
  }
  if (animal.approximate_age_years !== null) {
    return `${animal.approximate_age_years} yr${animal.approximate_age_years === 1 ? '' : 's'} (approx.)`
  }
  return '—'
}

export default function AnimalsListPage() {
  const [animals, setAnimals] = useState<Animal[]>([])
  const [locations, setLocations] = useState<LocationOption[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  async function load() {
    setLoading(true)
    setError(null)
    try {
      const [animalList, locationList] = await Promise.all([
        apiClient.get<Animal[]>('/animals'),
        apiClient.get<LocationOption[]>('/reference/locations'),
      ])
      setAnimals(animalList)
      setLocations(locationList)
    } catch {
      setError('Could not load your animals. Please check your connection and try again.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  function locationLabel(locationId: string): string {
    const loc = locations.find((l) => l.id === locationId)
    return loc ? `${loc.village}, ${loc.district}` : '—'
  }

  async function handleDelete(animalId: string) {
    if (!window.confirm('Remove this animal record? This cannot be undone.')) return
    setDeletingId(animalId)
    try {
      await apiClient.delete(`/animals/${animalId}`)
      setAnimals((prev) => prev.filter((a) => a.id !== animalId))
    } catch {
      setError('Could not remove that animal. Please try again.')
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div className="page">
      <PageHeader
        title="My animals"
        description="Individual animal records you can link to a future health report."
        actionTo="/animals/new"
        actionLabel="Add animal"
      />

      {loading && <p className="loading-text">Loading…</p>}
      {error && <Alert variant="error">{error}</Alert>}

      {!loading && !error && animals.length === 0 && (
        <EmptyState
          icon="animal"
          title="No animals recorded yet"
          description="Add your first animal to start building individual health records."
          actionTo="/animals/new"
          actionLabel="Add animal"
        />
      )}

      {animals.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Tag / Name</th>
                <th>Type</th>
                <th>Age</th>
                <th>Location</th>
                <th aria-label="Actions"></th>
              </tr>
            </thead>
            <tbody>
              {animals.map((animal) => (
                <tr key={animal.id}>
                  <td data-label="Tag / Name">{animal.name_or_tag || '—'}</td>
                  <td data-label="Type">
                    <AnimalTypeBadge type={animal.animal_type} />
                  </td>
                  <td data-label="Age">{describeAge(animal)}</td>
                  <td data-label="Location">{locationLabel(animal.location_id)}</td>
                  <td className="data-table-actions" data-label="Actions">
                    <Link to={`/animals/${animal.id}/edit`} className="icon-link">
                      <Icon name="edit" size={15} />
                      Edit
                    </Link>
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => void handleDelete(animal.id)}
                      disabled={deletingId === animal.id}
                    >
                      <Icon name="trash" size={15} />
                      {deletingId === animal.id ? 'Removing…' : 'Remove'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <p className="page-footnote">
        <Link to="/herds">Manage herds instead →</Link>
      </p>
    </div>
  )
}
