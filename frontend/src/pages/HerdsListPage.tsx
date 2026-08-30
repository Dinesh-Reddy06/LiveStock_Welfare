import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { apiClient } from '../api/apiClient'
import Alert from '../components/Alert'
import { AnimalTypeBadge } from '../components/Badge'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import type { Herd, LocationOption } from '../types'

export default function HerdsListPage() {
  const [herds, setHerds] = useState<Herd[]>([])
  const [locations, setLocations] = useState<LocationOption[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  async function load() {
    setLoading(true)
    setError(null)
    try {
      const [herdList, locationList] = await Promise.all([
        apiClient.get<Herd[]>('/herds'),
        apiClient.get<LocationOption[]>('/reference/locations'),
      ])
      setHerds(herdList)
      setLocations(locationList)
    } catch {
      setError('Could not load your herds. Please check your connection and try again.')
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

  async function handleDelete(herdId: string) {
    if (!window.confirm('Remove this herd record? This cannot be undone.')) return
    setDeletingId(herdId)
    try {
      await apiClient.delete(`/herds/${herdId}`)
      setHerds((prev) => prev.filter((h) => h.id !== herdId))
    } catch {
      setError('Could not remove that herd. Please try again.')
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div className="page">
      <PageHeader
        title="My herds"
        description="Use a herd when you track animals as a group rather than individually."
        actionTo="/herds/new"
        actionLabel="Add herd"
      />

      {loading && <p className="loading-text">Loading…</p>}
      {error && <Alert variant="error">{error}</Alert>}

      {!loading && !error && herds.length === 0 && (
        <EmptyState
          icon="herd"
          title="No herds recorded yet"
          description="Group animals you manage together, like a flock or a backyard herd."
          actionTo="/herds/new"
          actionLabel="Add herd"
        />
      )}

      {herds.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Type</th>
                <th>Count</th>
                <th>Location</th>
                <th aria-label="Actions"></th>
              </tr>
            </thead>
            <tbody>
              {herds.map((herd) => (
                <tr key={herd.id}>
                  <td data-label="Name">{herd.herd_name || '—'}</td>
                  <td data-label="Type">
                    <AnimalTypeBadge type={herd.animal_type} />
                  </td>
                  <td data-label="Count">{herd.total_count}</td>
                  <td data-label="Location">{locationLabel(herd.location_id)}</td>
                  <td className="data-table-actions" data-label="Actions">
                    <Link to={`/herds/${herd.id}/edit`} className="icon-link">
                      <Icon name="edit" size={15} />
                      Edit
                    </Link>
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => void handleDelete(herd.id)}
                      disabled={deletingId === herd.id}
                    >
                      <Icon name="trash" size={15} />
                      {deletingId === herd.id ? 'Removing…' : 'Remove'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <p className="page-footnote">
        <Link to="/animals">Manage individual animals instead →</Link>
      </p>
    </div>
  )
}
