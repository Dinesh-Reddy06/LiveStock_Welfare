import { useMemo } from 'react'
import { useTranslation } from 'react-i18next'

import { useAdminAreas, useVillages } from '../api/hooks'
import type { Address } from '../types'
import LocationPicker from './LocationPicker'

interface AddressFieldsProps {
  value: Address
  onChange: (address: Address) => void
  /** Hides the map. Used where a precise point is meaningless — an
   *  official's jurisdiction is a district, not a spot on the ground. */
  hidePicker?: boolean
  /** Overrides the picker's caption, e.g. "Pin your clinic" for a vet. */
  pickerLabel?: string
  pickerHint?: string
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
export default function AddressFields({
  value,
  onChange,
  hidePicker = false,
  pickerLabel,
  pickerHint,
}: AddressFieldsProps) {
  const { t } = useTranslation()
  const { data: areas, isPending, isError } = useAdminAreas()

  const districts = useMemo(() => {
    if (!areas || !value.state) return []
    return areas.find((area) => area.name === value.state)?.districts ?? []
  }, [areas, value.state])

  // Third level of the hierarchy. Only fetched once a district is chosen.
  const { data: villages, isPending: villagesPending } = useVillages(value.state, value.district)
  // The hook only runs with BOTH a state and a district; without them the
  // query sits disabled and permanently "pending", which is not the same as
  // loading and must not be shown as such.
  const villagesLoading = Boolean(value.state && value.district) && villagesPending

  // Where the picker map should open: the chosen village's own published
  // centre. Not a guess — it comes from the gazetteer, and it is only a
  // starting view, never saved as the user's position.
  const villageCenter = useMemo(() => {
    const match = villages?.find((v) => v.name === value.village)
    if (!match || match.latitude === null || match.longitude === null) return null
    return { latitude: match.latitude, longitude: match.longitude }
  }, [villages, value.village])

  function handleVillageChange(name: string) {
    // Carry the gazetteer id alongside the name. THIS is what assignment
    // matches on; the name is for display. A village typed by hand, or one
    // the gazetteer does not know, simply has no id and falls back to name
    // matching on the backend.
    const match = villages?.find((v) => v.name === name)
    onChange({ ...value, village: name, village_id: match?.id ?? null })
  }

  // If the reference list can't be reached, fall back to plain text inputs
  // rather than trapping the user behind two empty dropdowns.
  const useFreeText = isError || (!isPending && !areas?.length)

  function handleStateChange(nextState: string) {
    // Changing state invalidates everything below it: a district does not
    // belong to the new state, and neither does the village or its id.
    onChange({ ...value, state: nextState, district: '', village: '', village_id: null })
  }

  function handleDistrictChange(nextDistrict: string) {
    // Same cascade one level down. Keeping a village id from the previous
    // district would be worse than keeping stale text — it would silently
    // point assignment at a village in the wrong district.
    onChange({ ...value, district: nextDistrict, village: '', village_id: null })
  }

  return (
    <>
      {/* Village is a datalist rather than a <select>: the gazetteer is good
          but not complete, and a farmer whose hamlet OpenStreetMap has never
          heard of must still be able to register. Picking a listed option
          attaches its id; typing a new name is still accepted. */}
      <label>
        {t('address.village')}
        <input
          value={value.village}
          onChange={(e) => handleVillageChange(e.target.value)}
          placeholder={t('address.villagePlaceholder')}
          list="address-village-options"
          autoComplete="off"
          required
        />
        <datalist id="address-village-options">
          {villages?.map((village) => (
            <option key={`${village.id ?? 'name'}-${village.name}`} value={village.name} />
          ))}
        </datalist>
        <span className="field-hint">
          {!value.district
            ? t('address.villageSelectDistrictFirst')
            : villagesLoading
              ? t('address.villageLoading')
              : villages && villages.length > 0
                ? t('address.villageHintWithList', { count: villages.length })
                : t('address.villageHint')}
        </span>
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
              onChange={(e) => handleDistrictChange(e.target.value)}
              placeholder={t('address.districtPlaceholder')}
              required
            />
          ) : (
            <select
              value={value.district}
              onChange={(e) => handleDistrictChange(e.target.value)}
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

      {/* LAST, deliberately: the map opens on the village chosen above, so it
          only makes sense once the hierarchy has been filled in. */}
      {!hidePicker && (
        <LocationPicker
          latitude={value.latitude ?? null}
          longitude={value.longitude ?? null}
          onChange={(latitude, longitude) => onChange({ ...value, latitude, longitude })}
          villageCenter={villageCenter}
          label={pickerLabel}
          hint={pickerHint}
        />
      )}
    </>
  )
}

export function emptyAddress(): Address {
  return {
    village: '',
    locality: null,
    block: null,
    district: '',
    state: '',
    pincode: null,
    village_id: null,
    latitude: null,
    longitude: null,
  }
}

/** Prefill the form from a saved location — used to default a report's
 *  incident location to the farmer's own registered address, which they can
 *  then edit if the case happened somewhere else. `locality`/`pincode`/
 *  `village_id` are read defensively because rows created before those
 *  columns existed do not carry them.
 *
 *  `pin` is the personal coordinate that belongs to the RECORD, not to the
 *  shared `locations` row: a farmer's own farm pin, carried over so a report
 *  filed from home starts already pinned at the farm. It is passed
 *  separately for exactly that reason — the location row cannot hold it,
 *  because everyone in the village shares that row. */
export function addressFromLocation(
  location:
    | {
        village: string
        locality?: string | null
        block: string | null
        district: string
        state: string
        pincode?: string | null
        village_id?: string | null
      }
    | null
    | undefined,
  pin?: { latitude: number | null; longitude: number | null } | null,
): Address {
  if (!location) return emptyAddress()
  return {
    village: location.village,
    locality: location.locality ?? null,
    block: location.block,
    district: location.district,
    state: location.state,
    pincode: location.pincode ?? null,
    village_id: location.village_id ?? null,
    // Both or neither — half a coordinate is not a position, and the backend
    // rejects a lone one.
    latitude: pin?.latitude ?? null,
    longitude: pin?.longitude ?? null,
  }
}

export function isAddressComplete(address: Address): boolean {
  return Boolean(address.village.trim() && address.district.trim() && address.state.trim())
}
