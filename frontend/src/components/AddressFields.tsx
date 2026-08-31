import { useTranslation } from 'react-i18next'

import type { Address } from '../types'

interface AddressFieldsProps {
  value: Address
  onChange: (address: Address) => void
}

/**
 * FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS (2026): the shared editable
 * Village / Block / District / State fields used everywhere an address used
 * to be a dropdown built from every other user's saved locations — signup,
 * the profile page, animal/herd forms, and a health report's incident
 * location. Always free-text, always the caller's own entry — never a
 * picklist of anyone else's address (Requirements Lock V2 section 19).
 */
export default function AddressFields({ value, onChange }: AddressFieldsProps) {
  const { t } = useTranslation()
  return (
    <>
      <label>
        {t('address.village')}
        <input
          value={value.village}
          onChange={(e) => onChange({ ...value, village: e.target.value })}
          placeholder={t('address.villagePlaceholder')}
          required
        />
      </label>
      <label>
        {t('address.blockOptional')}
        <input
          value={value.block ?? ''}
          onChange={(e) => onChange({ ...value, block: e.target.value || null })}
          placeholder={t('address.blockPlaceholder')}
        />
      </label>
      <div className="form-row">
        <label>
          {t('address.district')}
          <input
            value={value.district}
            onChange={(e) => onChange({ ...value, district: e.target.value })}
            placeholder={t('address.districtPlaceholder')}
            required
          />
        </label>
        <label>
          {t('address.state')}
          <input
            value={value.state}
            onChange={(e) => onChange({ ...value, state: e.target.value })}
            placeholder={t('address.statePlaceholder')}
            required
          />
        </label>
      </div>
    </>
  )
}

export function emptyAddress(): Address {
  return { village: '', block: null, district: '', state: '' }
}

export function addressFromLocation(location: { village: string; block: string | null; district: string; state: string } | null | undefined): Address {
  if (!location) return emptyAddress()
  return { village: location.village, block: location.block, district: location.district, state: location.state }
}

export function isAddressComplete(address: Address): boolean {
  return Boolean(address.village.trim() && address.district.trim() && address.state.trim())
}
