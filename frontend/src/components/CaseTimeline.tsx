import { useTranslation } from 'react-i18next'

import type { CaseUpdate } from '../types'
import { caseUpdateStatusLabel } from '../utils/caseStatus'
import Icon from './Icon'

interface CaseTimelineProps {
  updates: CaseUpdate[]
}

// FARMER shows as "You" (the timeline is always viewed by the case's own
// participants), while other roles show their role name.
const ROLE_LABEL_KEY: Record<string, string> = {
  FARMER: 'roleLabel.you',
  VETERINARIAN: 'roleLabel.VETERINARIAN',
  PARA_VET: 'roleLabel.PARA_VET',
  OFFICIAL: 'roleLabel.OFFICIAL',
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
  const { t } = useTranslation()

  if (updates.length === 0) {
    return <p className="section-hint">{t('caseTimeline.noActivity')}</p>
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
              {caseUpdateStatusLabel(t, update.status)}
              {update.updated_by_role && (
                <span className="case-timeline-actor">
                  {' '}
                  · {update.updated_by_role in ROLE_LABEL_KEY ? t(ROLE_LABEL_KEY[update.updated_by_role]) : update.updated_by_role}
                </span>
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
