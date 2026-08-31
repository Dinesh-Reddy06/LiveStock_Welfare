import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiClient } from '../api/apiClient'
import { useAuth } from '../context/AuthContext'
import type { LocationOption, WeatherContext } from '../types'
import Card from './Card'
import Icon, { type IconName } from './Icon'

function iconForCondition(condition: string | null): IconName {
  if (!condition) return 'cloud'
  const lower = condition.toLowerCase()
  if (lower.includes('thunder')) return 'storm'
  if (lower.includes('rain') || lower.includes('drizzle') || lower.includes('shower') || lower.includes('snow')) {
    return 'droplet'
  }
  if (lower.includes('clear')) return 'sun'
  return 'cloud' // partly cloudy, overcast, fog, mostly clear, ...
}

/**
 * Simple "weather app" style card for the Farmer Dashboard: current
 * conditions at the farmer's saved/default location, plus one short,
 * practical, non-diagnostic advisory. Reuses GET /profiles/me/weather ->
 * weather_service.get_weather_context, the same weather integration and
 * cache every other Phase 7 surface uses — nothing weather-specific is
 * duplicated here. Best-effort like every weather surface in this app:
 * unavailable weather never breaks the rest of the dashboard.
 */
export default function FarmerWeatherCard() {
  const { t } = useTranslation()
  const { profile } = useAuth()
  const [context, setContext] = useState<WeatherContext | null>(null)
  const [locations, setLocations] = useState<LocationOption[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    Promise.all([
      apiClient.get<WeatherContext>('/profiles/me/weather'),
      apiClient.get<LocationOption[]>('/reference/locations'),
    ])
      .then(([weatherContext, locationList]) => {
        if (cancelled) return
        setContext(weatherContext)
        setLocations(locationList)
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
  }, [])

  const weather = context?.weather ?? null
  const savedLocation = profile?.location_id ? locations.find((loc) => loc.id === profile.location_id) : undefined
  const locationLabel = savedLocation ? `${savedLocation.village}, ${savedLocation.district}` : undefined
  // The backend's own threshold-based advisories (heat/humidity/rainfall)
  // carry a stable `code` — render our own translated title/message keyed
  // by that code (interpolating the raw reading), rather than the
  // backend's pre-rendered English text. An advisory code with no
  // translation on file (future backend addition) falls back to the
  // backend's own text so nothing silently disappears.
  const firstAdvisory = context?.advisories?.[0]
  const advisoryText = firstAdvisory
    ? t(`weather.advisory.${firstAdvisory.code}.message`, {
        temp: weather?.temperature_c !== null && weather?.temperature_c !== undefined ? Math.round(weather.temperature_c) : '',
        humidity:
          weather?.humidity_percent !== null && weather?.humidity_percent !== undefined
            ? Math.round(weather.humidity_percent)
            : '',
        defaultValue: firstAdvisory.message,
      })
    : t('weather.defaultAdvisory')

  return (
    <Card className="weather-hero-card">
      <h2 className="section-heading">
        <Icon name="cloud" size={17} />
        {t('weather.localWeatherHeading')}
      </h2>

      {loading && <p className="loading-text">{t('weather.checkingWeather')}</p>}

      {!loading && !weather && (
        <p className="section-hint">{context?.unavailable_reason ?? t('weather.unavailable')}</p>
      )}

      {!loading && weather && (
        <>
          <div className="weather-hero-main">
            <span className="weather-hero-icon">
              <Icon name={iconForCondition(weather.weather_condition)} size={38} />
            </span>
            <div>
              <p className="weather-hero-temp">
                {weather.temperature_c !== null ? `${Math.round(weather.temperature_c)}°C` : '—'}
              </p>
              <p className="weather-hero-condition">{weather.weather_condition ?? t('weather.currentConditions')}</p>
            </div>
          </div>

          {locationLabel && (
            <p className="weather-hero-location">
              <Icon name="mapPin" size={12} /> {locationLabel}
            </p>
          )}

          {(weather.humidity_percent !== null || weather.rainfall_mm !== null) && (
            <div className="weather-hero-extra">
              {weather.humidity_percent !== null && (
                <span>
                  {t('weather.humidity')} {Math.round(weather.humidity_percent)}%
                </span>
              )}
              {weather.rainfall_mm !== null && (
                <span>
                  {t('weather.rainfall')} {weather.rainfall_mm.toFixed(1)} mm
                </span>
              )}
            </div>
          )}

          <p className="weather-hero-advisory">{advisoryText}</p>
        </>
      )}
    </Card>
  )
}
