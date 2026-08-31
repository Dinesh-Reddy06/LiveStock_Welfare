import { type FormEvent, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiClient, ApiError } from '../api/apiClient'
import type { DistrictAssignment } from '../types'
import Alert from './Alert'
import Card from './Card'
import Icon, { type IconName } from './Icon'

interface DistrictAssignmentCardProps {
  icon: IconName
  title: string
  description: string
  emptyHint: string
  getPath: string
  putPath: string
}

/**
 * A small, reusable "which districts do you cover / are you responsible
 * for" editor — used on My Profile for a veterinarian's/para-vet's service
 * areas and an official's jurisdiction, since both are the same underlying
 * shape (see DistrictAssignment in types/index.ts and geo_service.py on the
 * backend).
 *
 * FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS (2026, req #8/#16): this used
 * to preload every district in the system as a giant checkbox list fetched
 * from `/reference/districts` — exactly the anti-pattern the requirements
 * forbid ("do not preload all districts"). The backend now automatically
 * folds the professional's own current district into this list the moment
 * they save their profile address (geo_service.ensure_own_district_coverage),
 * additively and without ever removing a manually-added extra district — so
 * this editor's job is now just to show whatever districts are currently on
 * file (already including their own) as removable chips, plus a free-text
 * field to add another one they also cover. No directory of every district,
 * or of any other user's address, is ever fetched or shown here.
 *
 * title/description/emptyHint are passed in already-translated by the
 * caller (MyProfilePage), since they differ per role; everything else
 * here (loading/error/save copy) is translated locally.
 */
export default function DistrictAssignmentCard({
  icon,
  title,
  description,
  emptyHint,
  getPath,
  putPath,
}: DistrictAssignmentCardProps) {
  const { t } = useTranslation()
  const [selected, setSelected] = useState<string[]>([])
  const [newDistrict, setNewDistrict] = useState('')
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [savedMessage, setSavedMessage] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const assignment = await apiClient.get<DistrictAssignment>(getPath)
        if (cancelled) return
        setSelected(assignment.districts)
      } catch {
        if (!cancelled) setLoadError(t('districtAssignment.loadError'))
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [getPath, t])

  function remove(district: string) {
    setSelected((prev) => prev.filter((d) => d !== district))
  }

  function handleAdd(e: FormEvent) {
    e.preventDefault()
    const trimmed = newDistrict.trim()
    if (!trimmed) return
    setSelected((prev) => (prev.some((d) => d.toLowerCase() === trimmed.toLowerCase()) ? prev : [...prev, trimmed]))
    setNewDistrict('')
  }

  async function handleSave() {
    setSaving(true)
    setSaveError(null)
    setSavedMessage(null)
    try {
      const result = await apiClient.put<DistrictAssignment>(putPath, { districts: selected })
      setSelected(result.districts)
      setSavedMessage(t('districtAssignment.saved'))
    } catch (err) {
      setSaveError(err instanceof ApiError ? String(err.detail ?? err.message) : t('districtAssignment.saveError'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card>
      <h2 className="section-heading">
        <Icon name={icon} size={18} />
        {title}
      </h2>
      <p className="page-header-description">{description}</p>

      {loading && <p className="loading-text">{t('common.loading')}</p>}
      {loadError && <Alert variant="error">{loadError}</Alert>}

      {!loading && !loadError && (
        <>
          {selected.length === 0 ? (
            <p className="section-hint">{emptyHint}</p>
          ) : (
            <div className="radio-group" role="group" aria-label={title}>
              {selected.map((district) => (
                <span key={district} className="radio-chip radio-chip-selected">
                  {district}
                  <button
                    type="button"
                    className="link-button"
                    aria-label={t('districtAssignment.remove', { district })}
                    onClick={() => remove(district)}
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
          )}

          <form onSubmit={handleAdd} className="form-row">
            <label>
              {t('districtAssignment.addLabel')}
              <input
                value={newDistrict}
                onChange={(e) => setNewDistrict(e.target.value)}
                placeholder={t('districtAssignment.addPlaceholder')}
              />
            </label>
            <button type="submit">{t('districtAssignment.add')}</button>
          </form>
          <p className="section-hint">{t('districtAssignment.addHint')}</p>

          {saveError && <Alert variant="error">{saveError}</Alert>}
          {savedMessage && <Alert variant="success">{savedMessage}</Alert>}

          <div className="form-actions">
            <button type="button" onClick={() => void handleSave()} disabled={saving}>
              <Icon name="checkCircle" size={16} />
              {saving ? t('common.saving') : t('common.save')}
            </button>
          </div>
        </>
      )}
    </Card>
  )
}
