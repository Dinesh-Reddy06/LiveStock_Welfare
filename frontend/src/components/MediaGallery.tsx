import { useCallback, useEffect, useRef, useState } from 'react'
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

/**
 * Uploaded photo/video evidence, as a grid of tiles that open full size.
 *
 * The bug this fixes: the tiles were `object-fit: cover` thumbnails and
 * nothing more. A vet reviewing a case could see that a farmer had attached
 * a photo of a lesion but could not actually look at it — which is most of
 * the value of attaching it. Every consumer of this component (vet case,
 * para-vet case, the farmer's own report) gets the viewer, because they all
 * render through here.
 *
 * Signed URLs are short-lived (10 min) and minted fresh by the backend on
 * each fetch; this renders whatever the caller just fetched and does not try
 * to refresh them itself. If one has expired the image fails to load, and
 * the tile says so rather than showing a broken-image glyph.
 */
export default function MediaGallery({ media, onDelete, deletingId }: MediaGalleryProps) {
  const { t } = useTranslation()
  const [openIndex, setOpenIndex] = useState<number | null>(null)
  const [failed, setFailed] = useState<Record<string, true>>({})
  const closeButtonRef = useRef<HTMLButtonElement | null>(null)
  // Where focus was before the viewer opened, so it can be handed back.
  const lastFocusedRef = useRef<HTMLElement | null>(null)

  const close = useCallback(() => setOpenIndex(null), [])

  const step = useCallback(
    (delta: number) => {
      setOpenIndex((current) => {
        if (current === null || media.length === 0) return current
        // Wrap, so arrowing past the end returns to the start rather than
        // dead-ending.
        return (current + delta + media.length) % media.length
      })
    },
    [media.length],
  )

  // Keyboard: Escape closes, arrows move between items. Bound while open
  // only, so this component adds no listeners at rest.
  useEffect(() => {
    if (openIndex === null) return
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault()
        close()
      } else if (event.key === 'ArrowRight') {
        event.preventDefault()
        step(1)
      } else if (event.key === 'ArrowLeft') {
        event.preventDefault()
        step(-1)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [openIndex, close, step])

  // Move focus into the dialog when it opens and back out when it closes, so
  // a keyboard user is not left tabbing through the page behind the overlay.
  useEffect(() => {
    if (openIndex === null) {
      lastFocusedRef.current?.focus()
      lastFocusedRef.current = null
      return
    }
    lastFocusedRef.current = document.activeElement as HTMLElement | null
    closeButtonRef.current?.focus()
  }, [openIndex])

  // Stop the page behind the overlay from scrolling under it.
  useEffect(() => {
    if (openIndex === null) return
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = previous
    }
  }, [openIndex])

  if (media.length === 0) {
    return <p className="section-hint">{t('media.noneAttached')}</p>
  }

  const active = openIndex === null ? null : media[openIndex]

  return (
    <>
      <div className="media-grid">
        {media.map((item, index) => (
          <div key={item.id} className="media-tile">
            {/* A button, not a click handler on the image: this is a real
                control, so it must be reachable by keyboard and announced
                as activatable. */}
            <button
              type="button"
              className="media-tile-open"
              onClick={() => setOpenIndex(index)}
              aria-label={t('media.openAria')}
            >
              {item.media_type === 'IMAGE' ? (
                <img
                  src={item.url}
                  alt={t('media.thumbnailAlt')}
                  loading="lazy"
                  onError={() => setFailed((prev) => ({ ...prev, [item.id]: true }))}
                />
              ) : (
                <>
                  <video src={item.url} preload="metadata" muted />
                  <span className="media-tile-play" aria-hidden="true">
                    <Icon name="chevronRight" size={16} />
                  </span>
                </>
              )}
              {failed[item.id] && <span className="media-tile-failed">{t('media.failedToLoad')}</span>}
            </button>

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

      {active && (
        <div
          className="media-viewer"
          role="dialog"
          aria-modal="true"
          aria-label={t('media.viewerAria')}
          // Backdrop click closes; a click that started inside the figure
          // does not, so dragging to select text cannot close the viewer.
          onClick={(event) => {
            if (event.target === event.currentTarget) close()
          }}
        >
          <div className="media-viewer-bar">
            {media.length > 1 && (
              <span className="media-viewer-count">
                {t('media.counter', { current: (openIndex ?? 0) + 1, total: media.length })}
              </span>
            )}
            <button
              type="button"
              ref={closeButtonRef}
              className="media-viewer-close"
              onClick={close}
              aria-label={t('media.closeAria')}
            >
              <Icon name="close" size={20} />
            </button>
          </div>

          {media.length > 1 && (
            <button
              type="button"
              className="media-viewer-nav media-viewer-prev"
              onClick={() => step(-1)}
              aria-label={t('media.previousAria')}
            >
              <Icon name="chevronRight" size={22} />
            </button>
          )}

          <figure className="media-viewer-figure">
            {active.media_type === 'IMAGE' ? (
              <img src={active.url} alt={t('media.fullSizeAlt')} />
            ) : (
              <video src={active.url} controls autoPlay />
            )}
          </figure>

          {media.length > 1 && (
            <button
              type="button"
              className="media-viewer-nav media-viewer-next"
              onClick={() => step(1)}
              aria-label={t('media.nextAria')}
            >
              <Icon name="chevronRight" size={22} />
            </button>
          )}
        </div>
      )}
    </>
  )
}
