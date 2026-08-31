import { useTranslation } from 'react-i18next'

import type { MediaItem } from '../types'
import Icon from './Icon'

interface MediaGalleryProps {
  media: MediaItem[]
  /** Only passed by the farmer's own report view — a vet never gets a
   * delete affordance here (and the backend would reject it anyway). */
  onDelete?: (mediaId: string) => void
  deletingId?: string | null
}

/** Read-only-by-default grid of uploaded photo/video evidence. Signed URLs
 * are short-lived (10 min) — this simply renders whatever the caller just
 * fetched; it does not attempt to refresh them itself. */
export default function MediaGallery({ media, onDelete, deletingId }: MediaGalleryProps) {
  const { t } = useTranslation()
  if (media.length === 0) {
    return <p className="section-hint">{t('media.noneAttached')}</p>
  }

  return (
    <div className="media-grid">
      {media.map((item) => (
        <div key={item.id} className="media-tile">
          {item.media_type === 'IMAGE' ? (
            <img src={item.url} alt="Uploaded evidence" loading="lazy" />
          ) : (
            <video src={item.url} controls preload="metadata" />
          )}
          {onDelete && (
            <button
              type="button"
              className="media-tile-remove"
              onClick={() => onDelete(item.id)}
              disabled={deletingId === item.id}
              aria-label={t('media.removeAria')}
            >
              <Icon name="trash" size={14} />
            </button>
          )}
        </div>
      ))}
    </div>
  )
}
