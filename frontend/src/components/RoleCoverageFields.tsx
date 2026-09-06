import { useTranslation } from 'react-i18next'

import type { Role } from '../types'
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
 *     field for it).
 * Shared between SignupPage and FinishSetupPage so both stay in sync.
 */
export interface RoleCoverageValue {
  primaryDistrict: string
  serviceAreas: string[]
  department: string
  designation: string
  // PHASE 2 (2026), item 2: a generic professional identifier — the vet's
  // veterinary-council registration/license number, the para-vet's
  // employee/registration number, or the official's employee ID. Required
  // for the three professional roles, same as the fields above.
  professionalIdNumber: string
}

export function emptyRoleCoverage(): RoleCoverageValue {
  return { primaryDistrict: '', serviceAreas: [''], department: '', designation: '', professionalIdNumber: '' }
}

export function isRoleCoverageComplete(role: Role, value: RoleCoverageValue): boolean {
  if (role === 'VETERINARIAN' || role === 'PARA_VET') {
    const areas = value.serviceAreas.map((a) => a.trim()).filter(Boolean)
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

interface RoleCoverageFieldsProps {
  role: Role
  value: RoleCoverageValue
  onChange: (value: RoleCoverageValue) => void
}

export default function RoleCoverageFields({ role, value, onChange }: RoleCoverageFieldsProps) {
  const { t } = useTranslation()

  if (role !== 'VETERINARIAN' && role !== 'PARA_VET' && role !== 'OFFICIAL') return null

  function setServiceArea(index: number, text: string) {
    const next = [...value.serviceAreas]
    next[index] = text
    onChange({ ...value, serviceAreas: next })
  }

  function addServiceArea() {
    if (value.serviceAreas.length >= MAX_SERVICE_AREAS) return
    onChange({ ...value, serviceAreas: [...value.serviceAreas, ''] })
  }

  function removeServiceArea(index: number) {
    const next = value.serviceAreas.filter((_, i) => i !== index)
    onChange({ ...value, serviceAreas: next.length > 0 ? next : [''] })
  }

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
        <input
          value={value.primaryDistrict}
          onChange={(e) => onChange({ ...value, primaryDistrict: e.target.value })}
          placeholder={t('address.districtPlaceholder')}
          required
        />
      </label>

      {(role === 'VETERINARIAN' || role === 'PARA_VET') && (
        <div>
          <label>{t('auth.signup.serviceAreasLabel')}</label>
          <p className="section-hint">{t('auth.signup.serviceAreasHint', { max: MAX_SERVICE_AREAS })}</p>
          {value.serviceAreas.map((area, index) => (
            <div className="form-row" key={index}>
              <input
                value={area}
                onChange={(e) => setServiceArea(index, e.target.value)}
                placeholder={t('auth.signup.serviceAreaPlaceholder', { number: index + 1 })}
                required={index === 0}
              />
              {value.serviceAreas.length > 1 && (
                <button
                  type="button"
                  className="button-secondary"
                  onClick={() => removeServiceArea(index)}
                  aria-label={t('common.remove')}
                >
                  <Icon name="close" size={14} />
                </button>
              )}
            </div>
          ))}
          {value.serviceAreas.length < MAX_SERVICE_AREAS && (
            <button type="button" className="button-secondary" onClick={addServiceArea}>
              <Icon name="plus" size={14} />
              {t('auth.signup.addServiceArea')}
            </button>
          )}
        </div>
      )}
    </>
  )
}
