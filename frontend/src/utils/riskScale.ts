import type { CommunityAlertLevel } from '../types'

/**
 * The single risk vocabulary the geospatial map uses.
 *
 * Four display bands, derived ONLY from what the backend already decided —
 * never re-computed from raw counts here. The community surveillance engine
 * owns severity; this module owns how it is drawn. Keeping that boundary is
 * what stops the map and the alert list telling an official two different
 * stories about the same village.
 *
 * The mapping:
 *
 *   CRITICAL  an active community alert the engine classified HIGH
 *   HIGH      an active community alert at MEDIUM
 *   MODERATE  an active community alert at LOW, or individually severe
 *             reports with no community alert yet
 *   LOW       activity, but nothing the engine flagged
 *
 * Note MODERATE's second case: individually HIGH/URGENT reports are worth
 * showing on the map, but they are an INDIVIDUAL signal, so they can never
 * push an area past MODERATE on their own. Reaching HIGH or CRITICAL
 * requires the community engine to have raised an alert, which in turn
 * requires independent corroboration from more than one farm.
 */
export type RiskBand = 'LOW' | 'MODERATE' | 'HIGH' | 'CRITICAL'

export const RISK_BANDS: RiskBand[] = ['LOW', 'MODERATE', 'HIGH', 'CRITICAL']

interface RiskInput {
  max_alert_level: CommunityAlertLevel | null
  high_urgent_count: number
}

export function riskBandFor(area: RiskInput): RiskBand {
  if (area.max_alert_level === 'HIGH') return 'CRITICAL'
  if (area.max_alert_level === 'MEDIUM') return 'HIGH'
  if (area.max_alert_level === 'LOW') return 'MODERATE'
  // No community alert. Individually severe reports still deserve visibility,
  // but only as far as MODERATE — see the note above.
  if (area.high_urgent_count > 0) return 'MODERATE'
  return 'LOW'
}

/**
 * Fill colours: a four-step severity ramp that climbs in saturation AND
 * falls in lightness, so the bands stay ordered and distinguishable under
 * the most common forms of colour vision deficiency — and, just as
 * importantly here, stay legible on top of OpenStreetMap tiles, which are
 * themselves pale green, grey and beige. Markers are drawn with a white
 * stroke for the same reason (see IndiaRiskMap). Colour is never the only
 * cue: every marker also carries a size (see RISK_BAND_RADIUS) and a hover
 * label, and the legend spells each band out.
 */
export const RISK_BAND_COLOR: Record<RiskBand, string> = {
  LOW: '#2f7d55',
  MODERATE: '#e0a325',
  HIGH: '#dd5f26',
  CRITICAL: '#a11b21',
}

/** Leaflet CircleMarker radius in SCREEN PIXELS (it does not scale with
 *  zoom, which is what we want — a critical marker stays findable when
 *  zoomed out to the whole country). Size reinforces the band independently
 *  of hue, so the map never relies on colour alone. */
export const RISK_BAND_RADIUS: Record<RiskBand, number> = {
  LOW: 6,
  MODERATE: 8,
  HIGH: 11,
  CRITICAL: 14,
}

/** i18n key for each band's label. */
export const RISK_BAND_LABEL_KEY: Record<RiskBand, string> = {
  LOW: 'riskBand.low',
  MODERATE: 'riskBand.moderate',
  HIGH: 'riskBand.high',
  CRITICAL: 'riskBand.critical',
}
