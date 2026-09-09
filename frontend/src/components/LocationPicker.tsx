import 'leaflet/dist/leaflet.css'

import { useEffect, useMemo, useRef } from 'react'
import { MapContainer, Marker, TileLayer, useMap, useMapEvents } from 'react-leaflet'
import { useTranslation } from 'react-i18next'
import { Icon as LeafletIcon, type LeafletMouseEvent, type Marker as LeafletMarker } from 'leaflet'

import Icon from './Icon'

/**
 * Drop a pin on the exact spot. Used wherever a precise position is
 * collected: a farmer's farm, a vet or para-vet's clinic/base, and a report's
 * incident site.
 *
 * WHY A PIN AT ALL
 * ----------------
 * Every coordinate in this system used to be geocoded from typed text, and
 * for small Indian villages a geocoder is often wrong or silent — Gandamguda
 * near Bandlaguda and a different Gandamguda in the same district are
 * indistinguishable to a name search. A person who can see a map and place a
 * marker on their own farm settles that in one gesture, which is why a pinned
 * coordinate is stored as USER_PINNED and outranks every geocoded tier.
 *
 * The pin is PERSONAL. It is saved against the profile or the report that
 * collected it, never against the shared village row — two farmers in one
 * village share that row and would overwrite each other's farm.
 *
 * Deliberately NOT geolocation-on-load: asking for the browser's location
 * permission unprompted is hostile, and a farmer registering from their
 * child's phone in a different town would get a confidently wrong pin. The
 * map opens on the chosen village and waits to be told.
 */

const OSM_TILE_URL = 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png'
const OSM_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
const OSM_MAX_ZOOM = 19

/** Close enough to see individual buildings and field boundaries. */
const PIN_ZOOM = 15
/** Wider, for when we only know the village's centre and not the farm. */
const VILLAGE_ZOOM = 13
const INDIA_CENTER: [number, number] = [22.5, 80.0]
const INDIA_ZOOM = 4

/**
 * Leaflet's default marker icon is loaded from relative image paths that
 * break under any bundler. Rather than the usual `delete L.Icon.Default`
 * monkey-patch, this declares its own icon explicitly against the pinned
 * copy of Leaflet's own images — no global mutation, and it cannot be
 * undone by another component doing the same thing differently.
 */
const markerIcon = new LeafletIcon({
  iconUrl: new URL('leaflet/dist/images/marker-icon.png', import.meta.url).href,
  iconRetinaUrl: new URL('leaflet/dist/images/marker-icon-2x.png', import.meta.url).href,
  shadowUrl: new URL('leaflet/dist/images/marker-shadow.png', import.meta.url).href,
  iconSize: [25, 41],
  iconAnchor: [12, 41],
  popupAnchor: [1, -34],
  shadowSize: [41, 41],
})

/** Click anywhere on the map to place (or move) the pin. */
function ClickToPlace({ onPick }: { onPick: (lat: number, lon: number) => void }) {
  useMapEvents({
    click(event: LeafletMouseEvent) {
      onPick(event.latlng.lat, event.latlng.lng)
    },
  })
  return null
}

/**
 * Recentres the map when the chosen village changes, but NOT when the user
 * moves the pin — dragging a marker and having the map jump out from under
 * you is horrible. Tracks the last centre it applied so it only acts on a
 * genuine change of village.
 */
function RecenterOnVillage({ center, zoom }: { center: [number, number] | null; zoom: number }) {
  const map = useMap()
  const applied = useRef<string>('')

  useEffect(() => {
    if (!center) return
    const key = `${center[0].toFixed(5)},${center[1].toFixed(5)}`
    if (applied.current === key) return
    applied.current = key
    map.setView(center, zoom)
  }, [center, zoom, map])

  return null
}

/** Keep Leaflet's internal viewport aligned with responsive form panels. */
function SyncMapSize() {
  const map = useMap()

  useEffect(() => {
    const container = map.getContainer()
    const invalidate = () => map.invalidateSize({ pan: false, animate: false })
    const frame = requestAnimationFrame(invalidate)
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(invalidate) : null

    invalidate()
    observer?.observe(container)

    return () => {
      cancelAnimationFrame(frame)
      observer?.disconnect()
    }
  }, [map])

  return null
}

export interface LocationPickerProps {
  /** The current pin, or null when nothing has been placed yet. */
  latitude: number | null
  longitude: number | null
  onChange: (latitude: number, longitude: number) => void
  /** Where to open the map — normally the selected village's own
   *  coordinate. Ignored once the user has pinned. */
  villageCenter?: { latitude: number; longitude: number } | null
  /** Shown above the map. Defaults to the generic "pin your location". */
  label?: string
  hint?: string
}

export default function LocationPicker({
  latitude,
  longitude,
  onChange,
  villageCenter,
  label,
  hint,
}: LocationPickerProps) {
  const { t } = useTranslation()
  const markerRef = useRef<LeafletMarker | null>(null)

  const pinned = latitude !== null && longitude !== null
  const position = useMemo<[number, number] | null>(
    () => (pinned ? [latitude as number, longitude as number] : null),
    [pinned, latitude, longitude],
  )

  // Open on the pin if there is one, otherwise the village, otherwise India.
  const center = useMemo<[number, number] | null>(() => {
    if (position) return position
    if (villageCenter) return [villageCenter.latitude, villageCenter.longitude]
    return null
  }, [position, villageCenter])

  const initialCenter = center ?? INDIA_CENTER
  const initialZoom = position ? PIN_ZOOM : villageCenter ? VILLAGE_ZOOM : INDIA_ZOOM

  return (
    <div className="location-picker location-picker-premium">
      <span className="form-label-text">{label ?? t('locationPicker.label')}</span>
      <p className="field-hint">{hint ?? t('locationPicker.hint')}</p>

      <div className="location-picker-frame">
        <div className="location-picker-toolbar">
          <span><Icon name="mapPin" size={14} /> {t('locationPicker.mapTitle')}</span>
          <span>{pinned ? t('locationPicker.adjustPin') : t('locationPicker.tapToPin')}</span>
        </div>
        <MapContainer
          center={initialCenter}
          zoom={initialZoom}
          scrollWheelZoom
          className="location-picker-canvas"
        >
          <TileLayer url={OSM_TILE_URL} attribution={OSM_ATTRIBUTION} maxZoom={OSM_MAX_ZOOM} />
          <SyncMapSize />
          <ClickToPlace onPick={onChange} />
          {/* Only follows the VILLAGE, never the pin — see the component. */}
          <RecenterOnVillage
            center={position ? null : villageCenter ? [villageCenter.latitude, villageCenter.longitude] : null}
            zoom={VILLAGE_ZOOM}
          />
          {position && (
            <Marker
              position={position}
              icon={markerIcon}
              draggable
              ref={markerRef}
              eventHandlers={{
                dragend() {
                  const next = markerRef.current?.getLatLng()
                  if (next) onChange(next.lat, next.lng)
                },
              }}
            />
          )}
        </MapContainer>
      </div>

      <p className={pinned ? 'location-picker-status is-set' : 'location-picker-status'}>
        <Icon name={pinned ? 'checkCircle' : 'mapPin'} size={14} />
        {pinned
          ? t('locationPicker.pinned', {
              // Six decimals is about 10cm — far more than needed, but it is
              // what was actually stored, and rounding the display would make
              // it look like the value drifted between visits.
              lat: (latitude as number).toFixed(6),
              lon: (longitude as number).toFixed(6),
            })
          : t('locationPicker.notPinned')}
      </p>
    </div>
  )
}
