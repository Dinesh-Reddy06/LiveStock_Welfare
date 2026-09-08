import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { useDeleteHerd, useHerds } from '../api/hooks'
import Alert from '../components/Alert'
import { AnimalTypeBadge } from '../components/Badge'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import type { Herd } from '../types'

export default function HerdsListPage() {
  const { t } = useTranslation()
  // Cached — see AnimalsListPage for the same pattern.
  const { data: herds = [], isPending, isError } = useHerds()
  const deleteHerd = useDeleteHerd()
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const loading = isPending
  const error = deleteError ?? (isError ? t('herds.loadError') : null)
  const deletingId = deleteHerd.isPending ? (deleteHerd.variables as string) : null

  // req #5: a herd's own address is carried directly on its record (no
  // directory of every location is fetched to look this up).
  function locationLabel(herd: Herd): string {
    return herd.address ? `${herd.address.village}, ${herd.address.district}` : '—'
  }

  async function handleDelete(herdId: string) {
    if (!window.confirm(t('herds.confirmDelete'))) return
    setDeleteError(null)
    try {
      await deleteHerd.mutateAsync(herdId)
    } catch {
      setDeleteError(t('herds.deleteFailed'))
    }
  }

  return (
    <div className="page">
      <PageHeader
        title={t('herds.heading')}
        description={t('herds.description')}
        actionTo="/herds/new"
        actionLabel={t('herds.addHerd')}
      />

      {loading && <p className="loading-text">{t('common.loading')}</p>}
      {error && <Alert variant="error">{error}</Alert>}

      {!loading && !error && herds.length === 0 && (
        <EmptyState
          icon="herd"
          title={t('herds.emptyTitle')}
          description={t('herds.emptyDescription')}
          actionTo="/herds/new"
          actionLabel={t('herds.addHerd')}
        />
      )}

      {herds.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>{t('herds.name')}</th>
                <th>{t('herds.type')}</th>
                <th>{t('herds.count')}</th>
                <th>{t('herds.location')}</th>
                <th aria-label="Actions"></th>
              </tr>
            </thead>
            <tbody>
              {herds.map((herd) => (
                <tr key={herd.id}>
                  <td data-label={t('herds.name')}>{herd.herd_name || '—'}</td>
                  <td data-label={t('herds.type')}>
                    <AnimalTypeBadge type={herd.animal_type} />
                  </td>
                  <td data-label={t('herds.count')}>{herd.total_count}</td>
                  <td data-label={t('herds.location')}>{locationLabel(herd)}</td>
                  <td className="data-table-actions" data-label="Actions">
                    <Link to={`/herds/${herd.id}/history`} className="icon-link">
                      <Icon name="activity" size={15} />
                      {t('common.history')}
                    </Link>
                    <Link to={`/herds/${herd.id}/edit`} className="icon-link">
                      <Icon name="edit" size={15} />
                      {t('common.edit')}
                    </Link>
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => void handleDelete(herd.id)}
                      disabled={deletingId === herd.id}
                    >
                      <Icon name="trash" size={15} />
                      {deletingId === herd.id ? t('common.removing') : t('common.remove')}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <p className="page-footnote">
        <Link to="/animals">{t('herds.manageAnimalsInstead')}</Link>
      </p>
    </div>
  )
}
