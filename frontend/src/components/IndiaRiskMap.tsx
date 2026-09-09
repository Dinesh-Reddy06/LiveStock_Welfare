import 'leaflet/dist/leaflet.css'

import { useEffect, useMemo, useRef } from 'react'
import { CircleMarker, MapContainer, Popup, TileLayer, Tooltip, useMap } from 'react-leaflet'
import { useTranslation } from 'react-i18next'
import type { LatLngBoundsExpression, Map as LeafletMap } from 'leaflet'

import type { GeospatialRiskData, VillageRisk } from '../types'
import {
  RISK_BANDS,
  RISK_BAND_COLOR,
  RISK_BAND_LABEL_KEY,
  RISK_BAND_RADIUS,
  riskBandFor,
  type RiskBand,
} from '../utils/riskScale'
import Icon from './Icon'

/**
 * The geospatial surveillance map: a real OpenStreetMap-backed Leaflet map.
 *
 * What replaced what, and why
 * ---------------------------
 * This used to be a hand-drawn SVG: an equirectangular projection of India's
 * bounding box with dots on a blank background. It was chosen to avoid tile
 * downloads on weak connections, and it was the wrong trade. It gave an
 * official no geographic context at all — no roads, no district shapes, no
 * neighbouring towns — so a dot told you a village had activity but nothing
 * about where that village actually is or what is around it. For outbreak
 * work, "what is nearby" is most of the question.
 *
 * OSM tiles are cached hard by the browser and only load for the viewport
 * you are actually looking at, so in practice this costs less than the
 * whole-country SVG did on a second visit — and it gives real pan, real
 * zoom, and real geography.
 *
 * Honesty rules, unchanged from the SVG version and enforced here too
 * -------------------------------------------------------------------
 *  - COLOUR comes only from `max_alert_level`, the community surveillance
 *    engine's own classification (see utils/riskScale.ts). The map never
 *    computes a severity of its own, so it cannot contradict the alert
 *    queue.
 *  - POSITION is never invented. A location with no coordinate is listed
 *    beside the map, not placed on it.
 *  - PRECISION is visible. Most small Indian villages cannot be geocoded, so
 *    a marker may sit on its district's or its state's published centroid
 *    rather than the village itself. Those are drawn as dashed, hollow rings
 *    and say so in their popup. A solid marker means the coordinate really
 *    is that place's own. Drawing an approximation as a precise point would
 *    put an outbreak in the wrong village, which is the one thing a
 *    surveillance map must never do.
 *
 * On markers vs clustering: this deployment has fourteen locations. Marker
 * clustering exists to make hundreds of overlapping pins legible, and adding
 * a clustering dependency for fourteen points would be weight with no
 * benefit. Circle markers sized and coloured by risk read better at this
 * scale. If the data grows into the hundreds, clustering is the change to
 * make, and it goes here.
 */

// Centre and zoom that frame mainland India plus the islands reasonably on
// a typical dashboard-sized panel.
const INDIA_CENTER: [number, number] = [22.5, 80.0]
const INDIA_ZOOM = 4

// OpenStreetMap's standard raster tiles. Attribution is required by their
// licence and is rendered by the TileLayer below — do not remove it.
const OSM_TILE_URL = 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png'
const OSM_ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
const OSM_MAX_ZOOM = 18

/** A village that actually has somewhere to be drawn. */
interface PlottedVillage extends VillageRisk {
  latitude: number
  longitude: number
}

function hasPosition(village: VillageRisk): village is PlottedVillage {
  return village.latitude !== null && village.longitude !== null
}

/**
 * Pans/zooms the map to fit whatever is plotted, once, on mount and whenever
 * the set of points changes. Leaflet's imperative API is reached through
 * `useMap`, which is the supported way to do this inside react-leaflet.
 */
function FitToData({ points }: { points: Array<[number, number]> }) {
  const map = useMap()
  const lastKey = useRef<string>('')

  const key = points.map((p) => p.join(',')).join('|')
  if (key !== lastKey.current) {
    lastKey.current = key
    if (points.length > 0) {
      const bounds: LatLngBoundsExpression = points
      // A single point would otherwise zoom to street level, which is a
      // false impression of precision for a district-level coordinate.
      map.fitBounds(bounds, { padding: [40, 40], maxZoom: points.length === 1 ? 8 : 12 })
    }
  }
  return null
}

/** Re-measure the map after route transitions, responsive changes, or card resize. */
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

interface IndiaRiskMapProps {
  data: GeospatialRiskData
}

export default function IndiaRiskMap({ data }: IndiaRiskMapProps) {
  const { t } = useTranslation()
  const mapRef = useRef<LeafletMap | null>(null)

  const allVillages = useMemo<VillageRisk[]>(
    () =>
      data.states.flatMap((state) =>
        state.districts.flatMap((district) => district.blocks.flatMap((block) => block.villages)),
      ),
    [data.states],
  )

  const plotted = useMemo(() => allVillages.filter(hasPosition), [allVillages])
  const unplotted = useMemo(() => allVillages.filter((v) => !hasPosition(v)), [allVillages])

  // Draw the most severe last so a critical marker is never hidden under a
  // low one where two locations share a district centroid.
  const ordered = useMemo(
    () => [...plotted].sort((a, b) => RISK_BANDS.indexOf(riskBandFor(a)) - RISK_BANDS.indexOf(riskBandFor(b))),
    [plotted],
  )

  const points = useMemo<Array<[number, number]>>(
    () => plotted.map((v) => [v.latitude, v.longitude]),
    [plotted],
  )

  return (
    <div className="risk-map">
      <div className="risk-map-frame">
        <MapContainer
          center={INDIA_CENTER}
          zoom={INDIA_ZOOM}
          scrollWheelZoom
          className="risk-map-canvas"
          ref={mapRef}
          // Keeps the whole world from repeating horizontally when zoomed out.
          worldCopyJump={false}
        >
          <TileLayer url={OSM_TILE_URL} attribution={OSM_ATTRIBUTION} maxZoom={OSM_MAX_ZOOM} />
          <SyncMapSize />
          <FitToData points={points} />

          {ordered.map((village) => {
            const band: RiskBand = riskBandFor(village)
            const approximate = village.coordinate_precision !== 'EXACT'
            return (
              <CircleMarker
                key={`${village.district}-${village.block ?? 'none'}-${village.village}`}
                center={[village.latitude, village.longitude]}
                radius={RISK_BAND_RADIUS[band]}
                pathOptions={{
                  // A precise coordinate is a solid disc with a white stroke
                  // — the stroke is what keeps it legible over pale green,
                  // grey and beige OSM tiles. An approximate one is a hollow
                  // dashed ring in the band colour, so the difference is
                  // visible at a glance and not only in the popup.
                  color: approximate ? RISK_BAND_COLOR[band] : '#ffffff',
                  weight: 2,
                  fillColor: RISK_BAND_COLOR[band],
                  fillOpacity: approximate ? 0.12 : 0.85,
                  dashArray: approximate ? '4 3' : undefined,
                }}
              >
                <Tooltip direction="top" offset={[0, -4]}>
                  {village.village} — {t(RISK_BAND_LABEL_KEY[band])}
                </Tooltip>
                <Popup>
                  <div className="risk-map-popup">
                    <h3>{village.village}</h3>
                    <p className="risk-map-popup-place">
                      {village.block ? `${village.block}, ` : ''}
                      {village.district}
                    </p>
                    <p className="risk-map-popup-band" style={{ color: RISK_BAND_COLOR[band] }}>
                      {t(RISK_BAND_LABEL_KEY[band])}
                    </p>
                    <dl className="risk-map-popup-stats">
                      <div>
                        <dt>{t('map.popupReporters')}</dt>
                        <dd>{village.reporter_count}</dd>
                      </div>
                      <div>
                        <dt>{t('map.popupReports')}</dt>
                        <dd>{village.report_count}</dd>
                      </div>
                      <div>
                        <dt>{t('map.popupSevere')}</dt>
                        <dd>{village.high_urgent_count}</dd>
                      </div>
                      <div>
                        <dt>{t('map.popupAlerts')}</dt>
                        <dd>{village.active_alert_count}</dd>
                      </div>
                    </dl>
                    {approximate && (
                      <p className="risk-map-popup-approx">
                        {village.coordinate_precision === 'DISTRICT'
                          ? t('map.approximateDistrict', { district: village.district })
                          : t('map.approximateState')}
                      </p>
                    )}
                  </div>
                </Popup>
              </CircleMarker>
            )
          })}
        </MapContainer>
      </div>

      <div className="risk-map-legend-row">
        <ul className="risk-map-legend" aria-label={t('map.legendAria')}>
          {RISK_BANDS.map((band) => (
            <li key={band}>
              <span
                className="risk-map-legend-swatch"
                style={{ background: RISK_BAND_COLOR[band] }}
                aria-hidden="true"
              />
              {t(RISK_BAND_LABEL_KEY[band])}
            </li>
          ))}
        </ul>
        <p className="risk-map-legend-note">
          <span className="risk-map-legend-ring" aria-hidden="true" />
          {t('map.approximateLegend')}
        </p>
      </div>

      {/* The non-visual equivalent of the map, and the honest home for
          anything that cannot be drawn. */}
      <p className="risk-map-caption">{t('map.caption', { days: data.window_days, count: plotted.length })}</p>

      {unplotted.length > 0 && (
        <p className="section-hint risk-map-unpositioned">
          <Icon name="mapPin" size={14} />
          {t('map.unpositioned', {
            count: unplotted.length,
            villages: unplotted.map((v) => v.village).join(', '),
          })}
        </p>
      )}
    </div>
  )
}
