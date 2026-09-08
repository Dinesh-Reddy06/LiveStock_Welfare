import { useTranslation } from 'react-i18next'

import { useMyWeather } from '../api/hooks'
import { useAuth } from '../context/AuthContext'
import Card from './Card'
import Icon from './Icon'

/**
 * "Weather-Related Livestock Health Risks" — the advisory section that sits
 * under the weather widget on the Farmer dashboard.
 *
 * What this is, and firmly is not
 * -------------------------------
 * It answers "given the weather right now, what is worth keeping an eye on
 * in my animals?". It is CONTEXTUAL, never diagnostic:
 *
 *   - Every item is phrased as possibility ("may increase the risk of…",
 *     "monitor for…"), and each states the reading that raised it, so a
 *     farmer can see exactly why they are being shown it.
 *   - It never says any animal has anything. It has not looked at a single
 *     health report.
 *   - It is completely separate from the triage and surveillance engines.
 *     Weather never moves an animal's triage level or a village's community
 *     risk. That separation is deliberate and load-bearing: an outbreak
 *     signal must come from reports, not from the fact that it rained.
 *
 * When conditions are unremarkable this says so rather than inventing
 * something to fill the space — a farmer who sees a warning every single
 * day stops reading them.
 *
 * PERFORMANCE: shares the exact same cached `/profiles/me/weather` query as
 * the weather card above it, so the two cards together cost ONE request,
 * cached for 30 minutes. Neither can delay the rest of the dashboard.
 */
export default function WeatherHealthRisksCard() {
  const { t } = useTranslation()
  const { profile } = useAuth()
  const { data: context, isPending } = useMyWeather(Boolean(profile))

  // Nothing useful to say without a reading — the weather card above
  // already explains that weather is unavailable, so stay silent rather
  // than repeating it.
  if (!isPending && !context?.weather) return null

  const risks = context?.health_risks ?? []

  return (
    <Card>
      <h2 className="section-heading">
        <Icon name="shield" size={17} />
        {t('weatherRisks.heading')}
      </h2>
      <p className="section-hint">{t('weatherRisks.intro')}</p>

      {isPending && <p className="loading-text">{t('weather.checkingWeather')}</p>}

      {!isPending && risks.length === 0 && (
        <p className="weather-risk-none">
          <Icon name="checkCircle" size={16} />
          {t('weatherRisks.noneToday')}
        </p>
      )}

      {risks.length > 0 && (
        <ul className="weather-risk-list">
          {risks.map((risk) => (
            <li key={risk.code} className="weather-risk-item">
              <h3 className="weather-risk-title">
                {/* Translate by stable code where a translation exists;
                    fall back to the backend's own text so a risk added
                    server-side never silently disappears from the UI. */}
                {t(`weatherRisks.item.${risk.code}.title`, { defaultValue: risk.title })}
              </h3>
              <p className="weather-risk-message">
                {t(`weatherRisks.item.${risk.code}.message`, { defaultValue: risk.message })}
              </p>
              <p className="weather-risk-because">{risk.because}</p>
            </li>
          ))}
        </ul>
      )}

      <p className="disclaimer-text">{t('weatherRisks.disclaimer')}</p>
    </Card>
  )
}
