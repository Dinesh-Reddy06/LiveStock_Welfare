import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { Symptom } from '../types'
import { symptomCategoryLabel, symptomLabel } from '../utils/symptomLabels'
import Icon from './Icon'

interface Props {
  symptoms: Symptom[]
  selectedIds: string[]
  onChange: (ids: string[]) => void
}

/**
 * Chip-based symptom picker. Same props/behavior as before (a controlled
 * list of selected symptom IDs) — only the presentation changed, to make a
 * long symptom list easier to scan and tap: grouped chips instead of a
 * stacked checkbox list, a live selected-count, and a client-side filter
 * box for quickly narrowing a long list (filters the already-fetched
 * `symptoms` prop only — no new API calls).
 */
export default function SymptomSelector({ symptoms, selectedIds, onChange }: Props) {
  const { t } = useTranslation()
  const [filter, setFilter] = useState('')

  function toggle(id: string) {
    onChange(
      selectedIds.includes(id)
        ? selectedIds.filter((existingId) => existingId !== id)
        : [...selectedIds, id],
    )
  }

  const filtered = useMemo(() => {
    const query = filter.trim().toLowerCase()
    if (!query) return symptoms
    // PHASE 1 (item 6): match against the translated display label (in the
    // user's current language) as well as the raw code/category — typing a
    // Hindi/Telugu word to filter now works, not just the English code.
    return symptoms.filter(
      (s) =>
        s.code.toLowerCase().includes(query) ||
        (s.category ?? '').toLowerCase().includes(query) ||
        symptomLabel(t, s.code).toLowerCase().includes(query) ||
        symptomCategoryLabel(t, s.category).toLowerCase().includes(query),
    )
  }, [symptoms, filter, t])

  const grouped = filtered.reduce<Record<string, Symptom[]>>((acc, symptom) => {
    const key = symptom.category ?? 'OTHER'
    acc[key] = acc[key] ? [...acc[key], symptom] : [symptom]
    return acc
  }, {})

  return (
    <div className="symptom-selector">
      <div className="symptom-selector-toolbar">
        <label className="symptom-filter">
          <Icon name="search" size={16} />
          <input
            type="text"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder={t('symptomSelector.filterPlaceholder')}
            aria-label={t('symptomSelector.filterAria')}
          />
        </label>
        <span className="symptom-selected-count">{t('symptomSelector.selectedCount', { count: selectedIds.length })}</span>
      </div>

      {Object.keys(grouped).length === 0 && (
        <p className="symptom-empty">{t('symptomSelector.noMatches', { query: filter })}</p>
      )}

      {Object.entries(grouped).map(([category, items]) => (
        <div key={category} className="symptom-group">
          <p className="symptom-group-label">{symptomCategoryLabel(t, category)}</p>
          <div className="symptom-chip-grid">
            {items.map((symptom) => {
              const selected = selectedIds.includes(symptom.id)
              return (
                <button
                  key={symptom.id}
                  type="button"
                  className={`symptom-chip${selected ? ' symptom-chip-selected' : ''}`}
                  aria-pressed={selected}
                  onClick={() => toggle(symptom.id)}
                >
                  {selected && <Icon name="checkCircle" size={14} />}
                  {symptomLabel(t, symptom.code)}
                </button>
              )
            })}
          </div>
        </div>
      ))}
    </div>
  )
}
