import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiClient } from '../api/apiClient'
import type { WeatherContext } from '../types'
import Card from './Card'
import Icon from './Icon'

interface EnvironmentalContextCardProps {
  /** Full API path for this context's weather endpoint — either
   * `/health-reports/{id}/weather` (farmer/vet), `/official/alerts/{id}/weather`
   * (official alert detail), or `/official/trends/weather` (official
   * trends/analytics — FINAL REMAINING FIXES pass, feature change). All
   * return the same `WeatherContext` shape, authorized by that endpoint's
   * own existing rules (see the backend routers) before this component
   * ever fetches. */
  endpoint: string
  /** i18n key for the closing disclaimer line. Defaults to the per-report
   * wording ("...separate from the health assessment above"), which only
   * makes sense next to one report/case/alert's own triage result. The
   * Trends page has no single "assessment above" to be separate from, so
   * it passes its own surveillance-flavored wording instead (see
   * OfficialTrendsPage.tsx and weather.surveillanceDisclaimer). */
  disclaimerKey?: string
}

function formatObservedAt(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

/**
 * Phase 7: self-fetching environmental context for a report/case/alert's
 * actual incident location. Deliberately a separate component with its own
 * independent fetch — never bundled into the surrounding page's own data —
 * so a slow or unreachable weather provider can never delay or block that
 * page from loading. A fetch failure is treated exactly like the backend's
 * own "no data available" case: weather is optional supporting context, so
 * this never renders an alarming error state, just a plain unavailable
 * message.
 */
export default function EnvironmentalContextCard({
  endpoint,
  disclaimerKey = 'weather.disclaimer',
}: EnvironmentalContextCardProps) {
  const { t } = useTranslation()
  const [context, setContext] = useState<WeatherContext | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    apiClient
      .get<WeatherContext>(endpoint)
      .then((data) => {
        if (!cancelled) setContext(data)
      })
      .catch(() => {
        if (!cancelled) setContext(null)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [endpoint])

  const weather = context?.weather ?? null

  return (
    <Card>
      <h2 className="section-heading">
        <Icon name="cloud" size={17} />
        {t('weather.conditionsHeading')}
      </h2>

      {loading && <p className="loading-text">{t('weather.checkingConditions')}</p>}

      {!loading && !weather && (
        <p className="section-hint">{context?.unavailable_reason ?? t('weather.unavailableForLocation')}</p>
      )}

      {!loading && weather && (
        <>
          <p className="section-hint" style={{ marginBottom: '0.75rem' }}>
            {weather.weather_condition ?? t('weather.currentConditions')} ·{' '}
            {t('weather.asOf', { time: formatObservedAt(weather.observed_at) })}
          </p>

          {/* PHASE 1 (item 5): weather.source is 'DISTRICT'/'STATE' only when
              this exact location had no reading of its own and a nearby
              location's real reading was borrowed instead — say so plainly
              rather than letting it look like this exact location's own
              live weather. */}
          {weather.source === 'DISTRICT' && (
            <p className="section-hint">{t('weather.approximateDistrictGeneric')}</p>
          )}
          {weather.source === 'STATE' && <p className="section-hint">{t('weather.approximateStateGeneric')}</p>}

          <div className="weather-stat-row">
            {weather.temperature_c !== null && (
              <div className="weather-stat">
                <span className="weather-stat-value">{Math.round(weather.temperature_c)}°C</span>
                <span className="weather-stat-label">{t('weather.temperature')}</span>
              </div>
            )}
            {weather.humidity_percent !== null && (
              <div className="weather-stat">
                <span className="weather-stat-value">{Math.round(weather.humidity_percent)}%</span>
                <span className="weather-stat-label">{t('weather.humidity')}</span>
              </div>
            )}
            {weather.rainfall_mm !== null && (
              <div className="weather-stat">
                <span className="weather-stat-value">{weather.rainfall_mm.toFixed(1)} mm</span>
                <span className="weather-stat-label">{t('weather.rainfall')}</span>
              </div>
            )}
          </div>

          {context && context.advisories.length > 0 && (
            <ul className="weather-advisory-list">
              {context.advisories.map((advisory) => (
                <li key={advisory.code}>
                  <Icon name="droplet" size={14} />
                  <div>
                    <strong>{t(`weather.advisory.${advisory.code}.title`, { defaultValue: advisory.title })}</strong>
                    <p>
                      {t(`weather.advisory.${advisory.code}.message`, {
                        temp: weather.temperature_c !== null ? Math.round(weather.temperature_c) : '',
                        humidity: weather.humidity_percent !== null ? Math.round(weather.humidity_percent) : '',
                        defaultValue: advisory.message,
                      })}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          )}

          <p className="disclaimer-text" style={{ marginTop: '0.75rem' }}>
            {t(disclaimerKey)}
          </p>
        </>
      )}
    </Card>
  )
}
