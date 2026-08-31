import { useEffect, useState } from 'react'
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
 * Phase 6 (Smart Geographic Routing & Jurisdiction Management): a small,
 * reusable "which districts do you cover / are you responsible for" editor
 * — used on My Profile for both a veterinarian's service areas and an
 * official's jurisdiction, since both are the same underlying shape (see
 * DistrictAssignment in types/index.ts and geo_service.py on the backend).
 *
 * Deliberately a plain multi-select checkbox list styled with the existing
 * .radio-chip look (see SignupPage's role picker) rather than a new
 * component or a map — this is a lightweight SIH prototype, not a full
 * administrative GIS tool, and every filtering rule on the backend already
 * treats an empty selection as a meaningful, safe "unscoped" state.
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
  const [allDistricts, setAllDistricts] = useState<string[]>([])
  const [selected, setSelected] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [savedMessage, setSavedMessage] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const [districts, assignment] = await Promise.all([
          apiClient.get<string[]>('/reference/districts'),
          apiClient.get<DistrictAssignment>(getPath),
        ])
        if (cancelled) return
        setAllDistricts(districts)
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

  function toggle(district: string) {
    setSelected((prev) => (prev.includes(district) ? prev.filter((d) => d !== district) : [...prev, district]))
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
          {allDistricts.length === 0 ? (
            <p className="section-hint">{t('districtAssignment.noDistricts')}</p>
          ) : (
            <div className="radio-group" role="group" aria-label={title}>
              {allDistricts.map((district) => (
                <label
                  key={district}
                  className={`radio-chip${selected.includes(district) ? ' radio-chip-selected' : ''}`}
                >
                  <input type="checkbox" checked={selected.includes(district)} onChange={() => toggle(district)} />
                  {district}
                </label>
              ))}
            </div>
          )}
          <p className="section-hint">
            {selected.length === 0 ? emptyHint : t('districtAssignment.selectedCount', { count: selected.length })}
          </p>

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
