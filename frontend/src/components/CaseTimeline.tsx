import type { CaseUpdate } from '../types'
import { STATUS_LABEL } from '../utils/caseStatus'
import Icon from './Icon'

interface CaseTimelineProps {
  updates: CaseUpdate[]
}

const ROLE_LABEL: Record<string, string> = {
  FARMER: 'You',
  FIELD_WORKER: 'Field worker',
  VETERINARIAN: 'Veterinarian',
  OFFICIAL: 'Official',
}

function formatWhen(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
  })
}

/** Chronological list of every status change on a case — shared by the
 * farmer's own report view and the vet's case review view. */
export default function CaseTimeline({ updates }: CaseTimelineProps) {
  if (updates.length === 0) {
    return <p className="section-hint">No activity yet.</p>
  }

  return (
    <ul className="case-timeline">
      {updates.map((update) => (
        <li key={update.id} className="case-timeline-item">
          <span className="case-timeline-dot">
            <Icon name="checkCircle" size={13} />
          </span>
          <div>
            <p className="case-timeline-status">
              {STATUS_LABEL[update.status]}
              {update.updated_by_role && (
                <span className="case-timeline-actor"> · {ROLE_LABEL[update.updated_by_role] ?? update.updated_by_role}</span>
              )}
            </p>
            {update.notes && <p className="case-timeline-notes">{update.notes}</p>}
            <p className="case-timeline-when">{formatWhen(update.created_at)}</p>
          </div>
        </li>
      ))}
    </ul>
  )
}
