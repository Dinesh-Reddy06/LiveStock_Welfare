import { type ChangeEvent, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import Icon from './Icon'

// Mirrors backend/app/models/media.py — client-side check is just a fast,
// friendly first pass; the backend re-validates both regardless.
const ALLOWED_TYPES = ['image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/quicktime', 'video/webm']
const MAX_FILE_SIZE_BYTES = 15 * 1024 * 1024

interface MediaUploaderProps {
  onUpload: (file: File) => Promise<void>
}

/** Farmer-only file picker for attaching photo/video evidence to a health
 * report. Kept intentionally simple (a single file input, one at a time) —
 * matches the "practical for a hackathon demo" scope in the brief. */
export default function MediaUploader({ onUpload }: MediaUploaderProps) {
  const { t } = useTranslation()
  const inputRef = useRef<HTMLInputElement>(null)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file) return
    setError(null)

    if (!ALLOWED_TYPES.includes(file.type)) {
      setError(t('media.unsupportedType'))
      if (inputRef.current) inputRef.current.value = ''
      return
    }
    if (file.size > MAX_FILE_SIZE_BYTES) {
      setError(t('media.tooLarge'))
      if (inputRef.current) inputRef.current.value = ''
      return
    }

    setUploading(true)
    try {
      await onUpload(file)
    } catch {
      setError(t('media.uploadFailed'))
    } finally {
      setUploading(false)
      if (inputRef.current) inputRef.current.value = ''
    }
  }

  return (
    <div className="media-uploader">
      <label className="button-secondary media-uploader-button">
        <Icon name={uploading ? 'clock' : 'upload'} size={16} />
        {uploading ? t('media.uploading') : t('media.addPhotoOrVideo')}
        <input
          ref={inputRef}
          type="file"
          accept={ALLOWED_TYPES.join(',')}
          onChange={(e) => void handleChange(e)}
          disabled={uploading}
          hidden
        />
      </label>
      <p className="section-hint">{t('media.acceptedFormats')}</p>
      {error && <p className="media-uploader-error">{error}</p>}
    </div>
  )
}
