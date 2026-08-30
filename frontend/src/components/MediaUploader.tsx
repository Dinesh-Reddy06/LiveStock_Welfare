import { type ChangeEvent, useRef, useState } from 'react'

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
  const inputRef = useRef<HTMLInputElement>(null)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file) return
    setError(null)

    if (!ALLOWED_TYPES.includes(file.type)) {
      setError('Unsupported file type. Please upload a JPEG/PNG/WebP photo or an MP4/MOV/WebM video.')
      if (inputRef.current) inputRef.current.value = ''
      return
    }
    if (file.size > MAX_FILE_SIZE_BYTES) {
      setError('File is too large (max 15 MB).')
      if (inputRef.current) inputRef.current.value = ''
      return
    }

    setUploading(true)
    try {
      await onUpload(file)
    } catch {
      setError('Could not upload that file. Please try again.')
    } finally {
      setUploading(false)
      if (inputRef.current) inputRef.current.value = ''
    }
  }

  return (
    <div className="media-uploader">
      <label className="button-secondary media-uploader-button">
        <Icon name={uploading ? 'clock' : 'upload'} size={16} />
        {uploading ? 'Uploading…' : 'Add photo or video'}
        <input
          ref={inputRef}
          type="file"
          accept={ALLOWED_TYPES.join(',')}
          onChange={(e) => void handleChange(e)}
          disabled={uploading}
          hidden
        />
      </label>
      <p className="section-hint">JPEG, PNG, WebP, MP4, MOV or WebM — up to 15 MB.</p>
      {error && <p className="media-uploader-error">{error}</p>}
    </div>
  )
}
