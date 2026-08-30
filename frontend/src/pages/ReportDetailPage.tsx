import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import Card from '../components/Card'
import CaseTimeline from '../components/CaseTimeline'
import Icon from '../components/Icon'
import MediaGallery from '../components/MediaGallery'
import MediaUploader from '../components/MediaUploader'
import UrgencyBadge from '../components/UrgencyBadge'
import type { HealthReportDetail, MediaItem } from '../types'
import { STATUS_STEPS, statusStepIndex } from '../utils/caseStatus'

/** Farmer's own view of a single health report: the triage result, the
 * status of any veterinary assistance request, photo/video evidence, and
 * the case activity timeline. (The veterinarian's view of the same report
 * is a separate, dedicated page — see VetCaseDetailPage.tsx.) */
export default function ReportDetailPage() {
  const { reportId } = useParams<{ reportId: string }>()

  const [detail, setDetail] = useState<HealthReportDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [requesting, setRequesting] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [deletingMediaId, setDeletingMediaId] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!reportId) return
    try {
      const loaded = await apiClient.get<HealthReportDetail>(`/health-reports/${reportId}`)
      setDetail(loaded)
      setError(null)
    } catch {
      setError('Could not load this report. It may not exist, or you may not have access to it.')
    } finally {
      setLoading(false)
    }
  }, [reportId])

  useEffect(() => {
    void load()
  }, [load])

  async function handleRequestAssistance() {
    if (!reportId) return
    setActionError(null)
    setRequesting(true)
    try {
      const updated = await apiClient.post<HealthReportDetail>(`/health-reports/${reportId}/request-assistance`, {})
      setDetail(updated)
    } catch (err) {
      setActionError(err instanceof ApiError ? String(err.detail ?? err.message) : 'Could not request assistance.')
    } finally {
      setRequesting(false)
    }
  }

  async function handleUpload(file: File) {
    if (!reportId) return
    const media = await apiClient.uploadFile<MediaItem>(`/health-reports/${reportId}/media`, file)
    setDetail((prev) => (prev ? { ...prev, media: [media, ...prev.media] } : prev))
  }

  async function handleDeleteMedia(mediaId: string) {
    if (!reportId) return
    setDeletingMediaId(mediaId)
    try {
      await apiClient.delete(`/health-reports/${reportId}/media/${mediaId}`)
      setDetail((prev) => (prev ? { ...prev, media: prev.media.filter((m) => m.id !== mediaId) } : prev))
    } catch {
      setActionError('Could not remove that file. Please try again.')
    } finally {
      setDeletingMediaId(null)
    }
  }

  if (loading) return <p className="loading-text">Loading…</p>
  if (error || !detail) return <Alert variant="error">{error ?? 'Report not found.'}</Alert>

  const stepIndex = statusStepIndex(detail.status)

  return (
    <div className="page page-narrow">
      <div>
        <Link to="/reports" className="icon-link">
          <Icon name="arrowLeft" size={14} />
          Back to my reports
        </Link>
        <h1 style={{ marginTop: '0.6rem' }}>
          {detail.animal_type} report — {detail.affected_count} affected
        </h1>
        <p className="page-header-description">Submitted {new Date(detail.created_at).toLocaleDateString()}</p>
      </div>

      <Card>
        <div className="severity-card-top" style={{ marginBottom: '0.5rem' }}>
          <UrgencyBadge level={detail.triage.triage_level} size="lg" />
        </div>
        <p className="guidance-text">{detail.triage.guidance}</p>
        <ul className="reasons-list" style={{ marginTop: '0.75rem' }}>
          {detail.triage.reasons.map((reason) => (
            <li key={reason}>
              <Icon name="chevronRight" size={14} />
              {reason}
            </li>
          ))}
        </ul>
      </Card>

      <Card>
        <h2 className="section-heading">
          <Icon name="stethoscope" size={17} />
          Veterinary assistance
        </h2>

        {detail.status === 'NEW' ? (
          <>
            <p className="section-hint">
              You haven&apos;t requested veterinary assistance for this report yet.
            </p>
            <button type="button" onClick={() => void handleRequestAssistance()} disabled={requesting}>
              <Icon name="stethoscope" size={16} />
              {requesting ? 'Requesting…' : 'Request veterinary assistance'}
            </button>
          </>
        ) : (
          <div className="status-stepper">
            {STATUS_STEPS.map((step, index) => (
              <div
                key={step.key}
                className={`status-stepper-item${index <= stepIndex ? ' status-stepper-item-done' : ''}`}
              >
                <span className="status-stepper-dot">
                  <Icon name={index < stepIndex ? 'checkCircle' : 'clock'} size={13} />
                </span>
                {step.label}
              </div>
            ))}
          </div>
        )}
        {actionError && <Alert variant="error">{actionError}</Alert>}
      </Card>

      {detail.status !== 'NEW' && (
        <Card>
          <h2 className="section-heading">
            <Icon name="activity" size={17} />
            Case activity
          </h2>
          <CaseTimeline updates={detail.case_updates} />
        </Card>
      )}

      <Card>
        <h2 className="section-heading">
          <Icon name="camera" size={17} />
          Photos &amp; videos
        </h2>
        <p className="section-hint">
          Attach evidence for a veterinarian to review — helpful whether or not you&apos;ve requested
          assistance yet.
        </p>
        <MediaGallery media={detail.media} onDelete={handleDeleteMedia} deletingId={deletingMediaId} />
        <MediaUploader onUpload={handleUpload} />
      </Card>
    </div>
  )
}
