import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import Alert from '../components/Alert'
import Card from '../components/Card'
import { apiClient, ApiError } from '../api/apiClient'
import type { ApplicationSummary, VerificationStatus } from '../types'

const _STATUS_FILTERS: (VerificationStatus | 'ALL')[] = ['PENDING', 'APPROVED', 'REJECTED', 'ALL']

/**
 * PHASE 2 (2026), items 6/7/8: the ADMIN-only professional verification
 * dashboard. Every call this page makes goes through GET/POST
 * /admin/applications*, which app/auth/dependencies.py's require_admin
 * guards server-side — this page is reachable in the UI only because
 * roleHomePath/RoleRoute route the ADMIN role here (see App.tsx), not
 * because that's what actually keeps a non-admin out.
 */
export default function AdminApplicationsPage() {
  const { t } = useTranslation()
  const [statusFilter, setStatusFilter] = useState<VerificationStatus | 'ALL'>('PENDING')
  const [applications, setApplications] = useState<ApplicationSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [rejectReasons, setRejectReasons] = useState<Record<string, string>>({})

  async function load() {
    setLoading(true)
    setError(null)
    try {
      const query = statusFilter === 'ALL' ? '' : `?status=${statusFilter}`
      const result = await apiClient.get<ApplicationSummary[]>(`/admin/applications${query}`)
      setApplications(result)
    } catch (err) {
      setError(err instanceof ApiError ? String(err.detail) : t('admin.loadFailed'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter])

  async function handleApprove(profileId: string) {
    setBusyId(profileId)
    try {
      await apiClient.post(`/admin/applications/${profileId}/approve`, {})
      await load()
    } catch (err) {
      setError(err instanceof ApiError ? String(err.detail) : t('admin.actionFailed'))
    } finally {
      setBusyId(null)
    }
  }

  async function handleReject(profileId: string) {
    setBusyId(profileId)
    try {
      await apiClient.post(`/admin/applications/${profileId}/reject`, { reason: rejectReasons[profileId] || null })
      await load()
    } catch (err) {
      setError(err instanceof ApiError ? String(err.detail) : t('admin.actionFailed'))
    } finally {
      setBusyId(null)
    }
  }

  async function handleViewDocument(profileId: string, documentId: string) {
    try {
      const blob = await apiClient.getBlob(`/admin/applications/${profileId}/documents/${documentId}`)
      const url = URL.createObjectURL(blob)
      window.open(url, '_blank', 'noopener,noreferrer')
    } catch {
      setError(t('admin.documentLoadFailed'))
    }
  }

  return (
    <div className="page">
      <h1>{t('admin.heading')}</h1>
      <div className="radio-group" role="tablist" aria-label={t('admin.filterLabel')}>
        {_STATUS_FILTERS.map((s) => (
          <button
            key={s}
            type="button"
            className={s === statusFilter ? 'button-primary' : 'button-secondary'}
            onClick={() => setStatusFilter(s)}
          >
            {t(`admin.status.${s}`)}
          </button>
        ))}
      </div>

      {error && <Alert variant="error">{error}</Alert>}
      {loading && <p className="loading-text">{t('common.loading')}</p>}
      {!loading && applications.length === 0 && <Alert variant="info">{t('admin.empty')}</Alert>}

      {applications.map((app) => (
        <Card key={app.profile_id}>
          <h2 style={{ fontSize: '1.05rem' }}>
            {app.full_name} — {t(`admin.roleLabel.${app.role}`)}
          </h2>
          <p className="section-hint">
            {app.email} {app.phone_number ? `• ${app.phone_number}` : ''}
          </p>
          <p>
            <strong>{t('admin.status.label')}:</strong> {t(`admin.status.${app.status}`)}
            {app.rejection_reason ? ` — ${app.rejection_reason}` : ''}
          </p>
          <p>
            <strong>{t('admin.addressLabel')}:</strong> {app.address_district ?? '—'}, {app.address_state ?? '—'}
          </p>
          {(app.role === 'VETERINARIAN' || app.role === 'PARA_VET') && (
            <p>
              <strong>{t('admin.coverageLabel')}:</strong> {app.primary_district ?? '—'} —{' '}
              {app.service_areas.join(', ') || '—'}
            </p>
          )}
          {app.role === 'OFFICIAL' && (
            <p>
              <strong>{t('admin.jurisdictionLabel')}:</strong> {app.primary_district ?? '—'} (
              {app.department ?? '—'} / {app.designation ?? '—'})
            </p>
          )}
          <p>
            <strong>{t('admin.professionalIdLabel')}:</strong> {app.professional_id_number ?? '—'}
          </p>

          <p>
            <strong>{t('admin.documentsLabel')}:</strong>
          </p>
          {app.documents.length === 0 ? (
            <p className="section-hint">{t('admin.noDocuments')}</p>
          ) : (
            <ul className="plain-list">
              {app.documents.map((doc) => (
                <li key={doc.id}>
                  {t(`auth.documents.type.${doc.document_type}`)}
                  {doc.original_filename ? ` — ${doc.original_filename}` : ''}{' '}
                  <button
                    type="button"
                    className="button-secondary"
                    onClick={() => void handleViewDocument(app.profile_id, doc.id)}
                  >
                    {t('admin.viewDocument')}
                  </button>
                </li>
              ))}
            </ul>
          )}

          {app.status === 'PENDING' && (
            <div className="form-row" style={{ marginTop: '0.75rem' }}>
              <button type="button" onClick={() => void handleApprove(app.profile_id)} disabled={busyId === app.profile_id}>
                {t('admin.approve')}
              </button>
              <input
                placeholder={t('admin.rejectReasonPlaceholder')}
                value={rejectReasons[app.profile_id] ?? ''}
                onChange={(e) => setRejectReasons((prev) => ({ ...prev, [app.profile_id]: e.target.value }))}
              />
              <button
                type="button"
                className="button-secondary"
                onClick={() => void handleReject(app.profile_id)}
                disabled={busyId === app.profile_id}
              >
                {t('admin.reject')}
              </button>
            </div>
          )}
        </Card>
      ))}
    </div>
  )
}
