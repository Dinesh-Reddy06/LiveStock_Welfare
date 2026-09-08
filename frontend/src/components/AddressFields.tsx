import { useMemo } from 'react'
import { useTranslation } from 'react-i18next'

import { useAdminAreas } from '../api/hooks'
import type { Address } from '../types'

interface AddressFieldsProps {
  value: Address
  onChange: (address: Address) => void
}

/**
 * THE address input for this application. One component, one shape, used
 * everywhere an address is captured: signup, finish-setup, animal and herd
 * forms, a facility registration, and a health report's incident location
 * when the case happened somewhere other than the farmer's own farm. There
 * is deliberately no second address format for "somewhere else" — the same
 * structured fields are collected either way, which is what lets one
 * geocoding strategy, one dedupe rule and one map serve all of them.
 *
 * Village / Locality / Block / District / State / PIN code.
 *
 * State and district are DEPENDENT DROPDOWNS over the canonical Indian
 * administrative list; village, locality and block stay free text, because
 * no canonical list of those exists.
 *
 * Why LOCALITY and PIN CODE exist: village + district was not specific
 * enough to place a farm. There is more than one Gandamguda in Ranga Reddy
 * district, and a geocoder handed the shorter string picks one of them
 * without saying so — which is exactly how a farmer ended up plotted at a
 * village they had never heard of. Both are optional, because plenty of real
 * rural addresses have neither, and the backend's geocoding ladder degrades
 * honestly (and labels its precision) when they are absent. But when they
 * are given, they are what makes the address resolve to the right place.
 *
 * Why the change: these were four free-text boxes, which is how one real
 * village ("Gandamguda") became five separate `locations` rows in this
 * deployment differing only by letter case and district spelling. Since the
 * surveillance engine and the geospatial rollup both group by exact
 * location, that silently disabled community clustering there. Picking the
 * district from a list removes that failure mode at the source; the backend
 * still normalizes whatever arrives (see location_reference.py), so an
 * older client or a direct API call cannot reintroduce it.
 *
 * PRIVACY: the dropdown is built from a static reference list shipped with
 * the backend. It is deliberately NOT a picklist of other users' saved
 * addresses — that directory was removed on purpose and is not coming back.
 *
 * PERFORMANCE: one cached request supplies every state and district in
 * India (~13 KB, cached for a day). Changing the state filters the district
 * list from data already in memory — no request per selection, which
 * matters on the connections this app is for.
 */
export default function AddressFields({ value, onChange }: AddressFieldsProps) {
  const { t } = useTranslation()
  const { data: areas, isPending, isError } = useAdminAreas()

  const districts = useMemo(() => {
    if (!areas || !value.state) return []
    return areas.find((area) => area.name === value.state)?.districts ?? []
  }, [areas, value.state])

  // If the reference list can't be reached, fall back to plain text inputs
  // rather than trapping the user behind two empty dropdowns.
  const useFreeText = isError || (!isPending && !areas?.length)

  function handleStateChange(nextState: string) {
    // Changing state invalidates the district: keeping the old one would
    // store a district that does not belong to the selected state.
    onChange({ ...value, state: nextState, district: '' })
  }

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
        <span className="field-hint">{t('address.villageHint')}</span>
      </label>

      <label>
        {t('address.localityOptional')}
        <input
          value={value.locality ?? ''}
          onChange={(e) => onChange({ ...value, locality: e.target.value || null })}
          placeholder={t('address.localityPlaceholder')}
        />
        <span className="field-hint">{t('address.localityHint')}</span>
      </label>

      <div className="form-row">
        <label>
          {t('address.blockOptional')}
          <input
            value={value.block ?? ''}
            onChange={(e) => onChange({ ...value, block: e.target.value || null })}
            placeholder={t('address.blockPlaceholder')}
          />
        </label>

        <label>
          {t('address.pincodeOptional')}
          <input
            value={value.pincode ?? ''}
            // Digits only, six of them. Filtering as the user types beats
            // rejecting on submit, and `inputMode` gets a numeric keypad on
            // a phone, which is what most farmers will be using.
            onChange={(e) =>
              onChange({ ...value, pincode: e.target.value.replace(/[^0-9]/g, '').slice(0, 6) || null })
            }
            placeholder={t('address.pincodePlaceholder')}
            inputMode="numeric"
            autoComplete="postal-code"
            maxLength={6}
          />
          <span className="field-hint">{t('address.pincodeHint')}</span>
        </label>
      </div>

      <div className="form-row">
        <label>
          {t('address.state')}
          {useFreeText ? (
            <input
              value={value.state}
              onChange={(e) => handleStateChange(e.target.value)}
              placeholder={t('address.statePlaceholder')}
              required
            />
          ) : (
            <select
              value={value.state}
              onChange={(e) => handleStateChange(e.target.value)}
              disabled={isPending}
              required
            >
              <option value="">
                {isPending ? t('common.loading') : t('address.selectState')}
              </option>
              {areas?.map((area) => (
                <option key={area.name} value={area.name}>
                  {area.name}
                </option>
              ))}
            </select>
          )}
        </label>

        <label>
          {t('address.district')}
          {useFreeText ? (
            <input
              value={value.district}
              onChange={(e) => onChange({ ...value, district: e.target.value })}
              placeholder={t('address.districtPlaceholder')}
              required
            />
          ) : (
            <select
              value={value.district}
              onChange={(e) => onChange({ ...value, district: e.target.value })}
              // A district only means something inside a state.
              disabled={!value.state || isPending}
              required
            >
              <option value="">
                {value.state ? t('address.selectDistrict') : t('address.selectStateFirst')}
              </option>
              {districts.map((district) => (
                <option key={district} value={district}>
                  {district}
                </option>
              ))}
            </select>
          )}
        </label>
      </div>
    </>
  )
}

export function emptyAddress(): Address {
  return { village: '', locality: null, block: null, district: '', state: '', pincode: null }
}

/** Prefill the form from a saved location — used to default a report's
 *  incident location to the farmer's own registered address, which they can
 *  then edit if the case happened somewhere else. `locality`/`pincode` are
 *  read defensively because rows created before those columns existed do not
 *  carry them. */
export function addressFromLocation(
  location:
    | {
        village: string
        locality?: string | null
        block: string | null
        district: string
        state: string
        pincode?: string | null
      }
    | null
    | undefined,
): Address {
  if (!location) return emptyAddress()
  return {
    village: location.village,
    locality: location.locality ?? null,
    block: location.block,
    district: location.district,
    state: location.state,
    pincode: location.pincode ?? null,
  }
}

export function isAddressComplete(address: Address): boolean {
  return Boolean(address.village.trim() && address.district.trim() && address.state.trim())
}
