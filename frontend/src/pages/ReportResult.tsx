import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'

import { apiClient, ApiError } from '../api/apiClient'
import Alert from '../components/Alert'
import Card from '../components/Card'
import Icon from '../components/Icon'
import UrgencyBadge from '../components/UrgencyBadge'
import type { HealthReportDetail, HealthReportResponse } from '../types'

const PROMINENT_LEVELS = new Set(['HIGH', 'URGENT'])

export default function ReportResult() {
  const location = useLocation()
  const navigate = useNavigate()
  const result = (location.state as { result?: HealthReportResponse } | null)?.result

  const [requesting, setRequesting] = useState(false)
  const [requestError, setRequestError] = useState<string | null>(null)

  // Reached directly (e.g. page refresh) without a report to show — send
  // back to the form rather than rendering an empty/broken result page.
  if (!result) return <Navigate to="/report" replace />

  const level = result.triage.triage_level
  const prominent = PROMINENT_LEVELS.has(level)

  async function handleRequestAssistance() {
    setRequestError(null)
    setRequesting(true)
    try {
      await apiClient.post<HealthReportDetail>(`/health-reports/${result!.id}/request-assistance`, {})
      navigate(`/reports/${result!.id}`)
    } catch (err) {
      const message =
        err instanceof ApiError ? String(err.detail ?? err.message) : 'Could not request assistance.'
      setRequestError(message)
    } finally {
      setRequesting(false)
    }
  }

  return (
    <div className="page page-narrow">
      <div className={`severity-card severity-${level.toLowerCase()}`}>
        <div className="severity-card-top">
          <span className="severity-card-icon">
            <Icon name={level === 'LOW' ? 'checkCircle' : 'alertTriangle'} size={30} />
          </span>
          <div>
            <p className="severity-card-eyebrow">Report submitted</p>
            <UrgencyBadge level={level} size="lg" />
          </div>
        </div>
        <p className="guidance-text">{result.triage.guidance}</p>
      </div>

      <Card>
        <h2 className="section-heading">
          <Icon name="info" size={17} />
          Why this level?
        </h2>
        <ul className="reasons-list">
          {result.triage.reasons.map((reason) => (
            <li key={reason}>
              <Icon name="chevronRight" size={14} />
              {reason}
            </li>
          ))}
        </ul>
      </Card>

      {/* Veterinary assistance is available regardless of triage level — it
          is only made visually more prominent for HIGH/URGENT results, per
          the "recommended but not restricted" requirement. */}
      <Card className={prominent ? 'vet-cta-card vet-cta-card-prominent' : 'vet-cta-card'}>
        <div className="vet-cta-icon">
          <Icon name="stethoscope" size={22} />
        </div>
        <div className="vet-cta-body">
          <h2>{prominent ? 'Veterinary attention is recommended' : 'Want a veterinarian to take a look?'}</h2>
          <p>
            {prominent
              ? 'This result suggests the situation may be serious. Requesting assistance connects your report to a veterinarian for review.'
              : 'You can voluntarily request veterinary assistance for this report at any time, even for a low-risk result.'}
          </p>
        </div>
        <button type="button" onClick={() => void handleRequestAssistance()} disabled={requesting}>
          <Icon name="stethoscope" size={16} />
          {requesting ? 'Requesting…' : 'Request veterinary assistance'}
        </button>
      </Card>
      {requestError && <Alert variant="error">{requestError}</Alert>}

      <p className="disclaimer-text">
        This is decision support, not a diagnosis — please involve a veterinarian for confirmation
        and treatment.
      </p>

      <div className="form-actions">
        <Link to="/dashboard" className="button-secondary">
          <Icon name="arrowLeft" size={15} />
          Back to dashboard
        </Link>
        <Link to={`/reports/${result.id}`} className="button-secondary">
          <Icon name="report" size={15} />
          View &amp; manage this report
        </Link>
        <Link to="/report" className="button-link">
          Report another issue
        </Link>
      </div>
    </div>
  )
}
