import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import type { VerificationDocument, VerificationDocumentType } from '../types'
import { VERIFICATION_DOCUMENT_TYPES } from '../types'
import Alert from './Alert'

/**
 * PHASE 2 (2026), items 2/3: lets the CALLER upload verification documents
 * to their own, already-created application (POST/GET /profiles/me/documents
 * — profile_id is always the authenticated caller, server-side, never a
 * value this component sends). Used both right after professional signup
 * (SignupPage) and from the pending-status page (AccountStatusPage), so a
 * user who skipped a document, or whose account was rejected for a missing
 * one, can add more without starting over.
 */
export default function VerificationDocumentUploader() {
  const { t } = useTranslation()
  const [documentType, setDocumentType] = useState<VerificationDocumentType>('GOVERNMENT_ID')
  const [file, setFile] = useState<File | null>(null)
  const [documents, setDocuments] = useState<VerificationDocument[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    let active = true
    apiClient
      .get<VerificationDocument[]>('/profiles/me/documents')
      .then((docs) => {
        if (active) setDocuments(docs)
      })
      .catch(() => {
        // Non-fatal — the uploader still works even if the initial list
        // fetch fails; the user just starts from an empty-looking list.
      })
      .finally(() => {
        if (active) setLoaded(true)
      })
    return () => {
      active = false
    }
  }, [])

  async function handleUpload() {
    if (!file) {
      setError(t('auth.documents.fileRequired'))
      return
    }
    setError(null)
    setBusy(true)
    try {
      const uploaded = await apiClient.uploadFileWithFields<VerificationDocument>(
        '/profiles/me/documents',
        file,
        { document_type: documentType },
      )
      setDocuments((prev) => [uploaded, ...prev])
      setFile(null)
    } catch (err) {
      setError(err instanceof ApiError ? String(err.detail) : t('auth.documents.uploadFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="form">
      <p className="section-hint">{t('auth.documents.hint')}</p>
      <div className="form-row">
        <label>
          {t('auth.documents.typeLabel')}
          <select value={documentType} onChange={(e) => setDocumentType(e.target.value as VerificationDocumentType)}>
            {VERIFICATION_DOCUMENT_TYPES.map((type) => (
              <option key={type} value={type}>
                {t(`auth.documents.type.${type}`)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('auth.documents.fileLabel')}
          <input
            type="file"
            accept="application/pdf,image/jpeg,image/png,image/webp"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </label>
      </div>
      {error && <Alert variant="error">{error}</Alert>}
      <button type="button" className="button-secondary" onClick={() => void handleUpload()} disabled={busy}>
        {busy ? t('auth.documents.uploading') : t('auth.documents.upload')}
      </button>

      {loaded && documents.length > 0 && (
        <ul className="plain-list">
          {documents.map((doc) => (
            <li key={doc.id}>
              {t(`auth.documents.type.${doc.document_type}`)}
              {doc.original_filename ? ` — ${doc.original_filename}` : ''}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
