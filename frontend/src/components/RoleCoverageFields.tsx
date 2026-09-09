import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useAdminAreas, useVillages } from '../api/hooks'
import type { Role, ServiceVillage } from '../types'
import Icon from './Icon'

const MAX_SERVICE_AREAS = 5

/**
 * PHASE 1 (items 7/9/10): role-specific registration fields, collected ONCE
 * at signup and never editable again afterward (see MyProfilePage, which
 * only ever displays what's saved here) —
 *   - VETERINARIAN / PARA_VET: one primary district + 1-5 service-area
 *     villages (capped client-side here; the backend enforces the same cap
 *     — see ProfileCreate._check_role_specific_fields).
 *   - OFFICIAL: department/organisation, designation, and the same
 *     `primaryDistrict` field reused as their single jurisdiction district
 *     (jurisdiction state is simply the address's own state — no separate
 *     field for it). District is the whole of an official's operational
 *     jurisdiction: they deliberately get no village service areas, because
 *     they are not the ones travelling to a case.
 * Shared between SignupPage and FinishSetupPage so both stay in sync.
 *
 * SERVICE AREAS ARE NOW IDENTITIES, NOT TEXT
 * ------------------------------------------
 * These used to be up to five free-text boxes, and case eligibility was
 * decided by comparing that text against a case's village text. Village
 * names repeat across India — there is more than one Gandamguda in Ranga
 * Reddy district — so "the strings match" and "it is the same village" are
 * different questions, and a vet serving one Gandamguda was being offered
 * cases from the other. Villages are now ticked from the district's
 * gazetteer and carry a stable `village_id`, which is what the backend
 * matches on.
 *
 * Typing a village the gazetteer has never heard of is still allowed and
 * still works — it is saved with a null id and falls back to name matching.
 * That path is marked in the UI rather than hidden, because it is genuinely
 * the weaker comparison and a professional should be able to see it.
 */
export interface RoleCoverageValue {
  primaryDistrict: string
  /** Villages this professional will cover, each with its gazetteer id when
   *  the gazetteer knows it. Empty for OFFICIAL and FARMER. */
  serviceVillages: ServiceVillage[]
  department: string
  designation: string
  // PHASE 2 (2026), item 2: a generic professional identifier — the vet's
  // veterinary-council registration/license number, the para-vet's
  // employee/registration number, or the official's employee ID. Required
  // for the three professional roles, same as the fields above.
  professionalIdNumber: string
}

export function emptyRoleCoverage(): RoleCoverageValue {
  return {
    primaryDistrict: '',
    serviceVillages: [],
    department: '',
    designation: '',
    professionalIdNumber: '',
  }
}

export function isRoleCoverageComplete(role: Role, value: RoleCoverageValue): boolean {
  if (role === 'VETERINARIAN' || role === 'PARA_VET') {
    const areas = value.serviceVillages.filter((v) => v.name.trim())
    return (
      Boolean(value.primaryDistrict.trim()) &&
      areas.length >= 1 &&
      areas.length <= MAX_SERVICE_AREAS &&
      Boolean(value.professionalIdNumber.trim())
    )
  }
  if (role === 'OFFICIAL') {
    return Boolean(
      value.primaryDistrict.trim() &&
        value.department.trim() &&
        value.designation.trim() &&
        value.professionalIdNumber.trim(),
    )
  }
  return true
}

/** Two entries are the same service area when their ids match, or — for a
 *  village with no id — when their names do. Never name-only when both have
 *  ids: that is the comparison this whole change exists to remove. */
function isSameVillage(a: ServiceVillage, b: ServiceVillage): boolean {
  if (a.village_id && b.village_id) return a.village_id === b.village_id
  if (a.village_id || b.village_id) return false
  return a.name.trim().toLowerCase() === b.name.trim().toLowerCase()
}

interface RoleCoverageFieldsProps {
  role: Role
  value: RoleCoverageValue
  onChange: (value: RoleCoverageValue) => void
  /** The state chosen in the address fields above. The district a
   *  professional covers is picked from that state's districts — a
   *  jurisdiction in one state and a home address in another is not a case
   *  this prototype supports, and pairing them keeps the district text
   *  identical to what reports are filed under. */
  state?: string
}

export default function RoleCoverageFields({ role, value, onChange, state }: RoleCoverageFieldsProps) {
  const { t } = useTranslation()
  const { data: areas, isPending, isError } = useAdminAreas()
  const [villageFilter, setVillageFilter] = useState('')

  const districts = useMemo(() => {
    if (!areas || !state) return []
    return areas.find((area) => area.name === state)?.districts ?? []
  }, [areas, state])

  const isFieldProfessional = role === 'VETERINARIAN' || role === 'PARA_VET'

  // The gazetteer for the district being covered. Only fetched once a
  // district is chosen, and only for the roles that have service areas —
  // an official never triggers this request.
  const { data: villages, isPending: villagesPending } = useVillages(
    isFieldProfessional ? state ?? '' : '',
    isFieldProfessional ? value.primaryDistrict : '',
  )

  // Disabled queries report `isPending` forever; only treat it as loading
  // once the query can actually run.
  const villagesLoading =
    Boolean(isFieldProfessional && state && value.primaryDistrict) && villagesPending

  const filteredVillages = useMemo(() => {
    const list = villages ?? []
    const needle = villageFilter.trim().toLowerCase()
    if (!needle) return list
    return list.filter((v) => v.name.toLowerCase().includes(needle))
  }, [villages, villageFilter])

  // Same graceful fallback as AddressFields: if the reference list is
  // unreachable, a text box is better than an empty dropdown.
  const useFreeText = isError || (!isPending && !areas?.length)

  if (role !== 'VETERINARIAN' && role !== 'PARA_VET' && role !== 'OFFICIAL') return null

  function setDistrict(nextDistrict: string) {
    // Changing the district invalidates every service area under it. Keeping
    // them would be worse than an empty list: a village id from the old
    // district would silently point eligibility at the wrong place.
    onChange({ ...value, primaryDistrict: nextDistrict, serviceVillages: [] })
    setVillageFilter('')
  }

  function toggleVillage(village: ServiceVillage) {
    const already = value.serviceVillages.find((v) => isSameVillage(v, village))
    if (already) {
      onChange({
        ...value,
        serviceVillages: value.serviceVillages.filter((v) => !isSameVillage(v, village)),
      })
      return
    }
    if (value.serviceVillages.length >= MAX_SERVICE_AREAS) return
    onChange({ ...value, serviceVillages: [...value.serviceVillages, village] })
  }

  /** Adds whatever is in the filter box as a service area the gazetteer does
   *  not list. The escape hatch for a hamlet OpenStreetMap has never heard
   *  of — without it, a real professional could not register at all. */
  function addTypedVillage() {
    const name = villageFilter.trim()
    if (!name || value.serviceVillages.length >= MAX_SERVICE_AREAS) return
    const candidate: ServiceVillage = { name, village_id: null }
    if (value.serviceVillages.some((v) => isSameVillage(v, candidate))) return
    onChange({ ...value, serviceVillages: [...value.serviceVillages, candidate] })
    setVillageFilter('')
  }

  const atCap = value.serviceVillages.length >= MAX_SERVICE_AREAS
  const typedIsNew =
    villageFilter.trim().length > 0 &&
    !filteredVillages.some((v) => v.name.toLowerCase() === villageFilter.trim().toLowerCase())

  return (
    <>
      <h2 className="section-heading" style={{ fontSize: '0.95rem' }}>
        {role === 'OFFICIAL' ? t('auth.signup.jurisdictionHeading') : t('auth.signup.coverageHeading')}
      </h2>
      <p className="section-hint">
        {role === 'OFFICIAL' ? t('auth.signup.jurisdictionHint') : t('auth.signup.coverageHint')}
      </p>

      <label>
        {t('auth.signup.professionalIdNumberLabel')}
        <input
          value={value.professionalIdNumber}
          onChange={(e) => onChange({ ...value, professionalIdNumber: e.target.value })}
          placeholder={
            role === 'OFFICIAL'
              ? t('auth.signup.professionalIdNumberPlaceholderOfficial')
              : t('auth.signup.professionalIdNumberPlaceholderVet')
          }
          required
        />
      </label>

      {role === 'OFFICIAL' && (
        <div className="form-row">
          <label>
            {t('auth.signup.departmentLabel')}
            <input
              value={value.department}
              onChange={(e) => onChange({ ...value, department: e.target.value })}
              placeholder={t('auth.signup.departmentPlaceholder')}
              required
            />
          </label>
          <label>
            {t('auth.signup.designationLabel')}
            <input
              value={value.designation}
              onChange={(e) => onChange({ ...value, designation: e.target.value })}
              placeholder={t('auth.signup.designationPlaceholder')}
              required
            />
          </label>
        </div>
      )}

      <label>
        {role === 'OFFICIAL' ? t('auth.signup.jurisdictionDistrictLabel') : t('auth.signup.primaryDistrictLabel')}
        {useFreeText ? (
          <input
            value={value.primaryDistrict}
            onChange={(e) => setDistrict(e.target.value)}
            placeholder={t('address.districtPlaceholder')}
            required
          />
        ) : (
          <select
            value={value.primaryDistrict}
            onChange={(e) => setDistrict(e.target.value)}
            disabled={!state || isPending}
            required
          >
            <option value="">
              {state ? t('address.selectDistrict') : t('address.selectStateFirst')}
            </option>
            {districts.map((district) => (
              <option key={district} value={district}>
                {district}
              </option>
            ))}
          </select>
        )}
      </label>

      {isFieldProfessional && (
        <div className="service-area-picker">
          <span className="form-label-text">{t('auth.signup.serviceAreasLabel')}</span>
          <p className="section-hint">{t('auth.signup.serviceAreasHint', { max: MAX_SERVICE_AREAS })}</p>

          {value.serviceVillages.length > 0 && (
            <ul className="service-area-chips">
              {value.serviceVillages.map((village) => (
                <li
                  key={village.village_id ?? `typed:${village.name.toLowerCase()}`}
                  className={
                    village.village_id ? 'service-area-chip' : 'service-area-chip is-unmatched'
                  }
                  // Spelled out rather than implied by the dashed border:
                  // this service area is matched by name, not identity.
                  title={village.village_id ? undefined : t('auth.signup.serviceAreaUnmatched')}
                >
                  {village.name}
                  <button
                    type="button"
                    onClick={() => toggleVillage(village)}
                    aria-label={t('common.remove')}
                  >
                    <Icon name="close" size={12} />
                  </button>
                </li>
              ))}
            </ul>
          )}

          {!value.primaryDistrict ? (
            <p className="field-hint">{t('auth.signup.serviceAreaSelectDistrictFirst')}</p>
          ) : (
            <>
              <input
                value={villageFilter}
                onChange={(e) => setVillageFilter(e.target.value)}
                placeholder={t('auth.signup.serviceAreaSearchPlaceholder')}
                // Enter adds a typed village instead of submitting the whole
                // signup form half-filled, which is what a bare input in a
                // form does by default.
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    if (typedIsNew) addTypedVillage()
                  }
                }}
                autoComplete="off"
                aria-label={t('auth.signup.serviceAreaSearchPlaceholder')}
              />

              <div className="service-area-list">
                {villagesLoading ? (
                  <p className="service-area-empty">{t('address.villageLoading')}</p>
                ) : filteredVillages.length === 0 ? (
                  <p className="service-area-empty">{t('auth.signup.serviceAreaNoMatches')}</p>
                ) : (
                  filteredVillages.map((village) => {
                    const entry: ServiceVillage = { name: village.name, village_id: village.id }
                    const checked = value.serviceVillages.some((v) => isSameVillage(v, entry))
                    return (
                      <label
                        className="service-area-option"
                        key={village.id ?? `name:${village.name}`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          // At the cap, the ticked ones stay untickable-off
                          // (so a mistake is fixable) but nothing new can be
                          // added — the backend enforces the same limit.
                          disabled={!checked && atCap}
                          onChange={() => toggleVillage(entry)}
                        />
                        {village.name}
                        {village.place_type && (
                          <span className="service-area-option-type">{village.place_type}</span>
                        )}
                      </label>
                    )
                  })
                )}
              </div>

              {typedIsNew && (
                <button
                  type="button"
                  className="button-secondary"
                  onClick={addTypedVillage}
                  disabled={atCap}
                  style={{ marginTop: '0.4rem' }}
                >
                  <Icon name="plus" size={14} />
                  {t('auth.signup.serviceAreaAddTyped', { name: villageFilter.trim() })}
                </button>
              )}

              <p className="field-hint">
                {atCap
                  ? t('auth.signup.serviceAreaAtCap', { max: MAX_SERVICE_AREAS })
                  : t('auth.signup.serviceAreaSelectedCount', {
                      count: value.serviceVillages.length,
                      max: MAX_SERVICE_AREAS,
                    })}
              </p>
            </>
          )}
        </div>
      )}
    </>
  )
}
