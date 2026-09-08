import { useMemo } from 'react'
import { useTranslation } from 'react-i18next'

import { useOfficialEnvironmentalTrends } from '../api/hooks'
import type { DailyEnvironment } from '../types'
import BarList from './BarList'
import Card from './Card'
import Icon from './Icon'

/**
 * "Environmental & Weather Trends" — the official surveillance view of
 * weather, on the Trends & Analytics page and nowhere else.
 *
 * Why this is not a weather widget
 * --------------------------------
 * A current-conditions widget answers a farmer's question: what is it like
 * outside right now, and what should I check on my animals today. That
 * belongs on the Farmer dashboard, and that is where it lives.
 *
 * An official reading this page is doing something different. They have just
 * looked at reports over time, the severity mix, the top symptoms and the
 * worst-affected locations. What makes environmental data worth their screen
 * space is whether it lines up with any of that — "lameness reports climbed
 * in the second week, and wet-ground conditions were present on eleven days
 * across four villages" is a surveillance observation; "it is 31°C in the
 * district office right now" is not. So this card shows the trend over the
 * SAME 30-day window as the charts above it, deliberately, so the two can be
 * read together.
 *
 * What it will not do
 * -------------------
 *   - It does not draw days it has no reading for. The report chart above
 *     zero-fills, correctly — a day with no reports had zero reports. A day
 *     with no thermometer reading did not have a temperature of zero, and
 *     inventing one on a decision-support screen would be worse than a gap.
 *   - It states its own coverage. Environmental history accumulates only as
 *     weather is actually looked up, so early on it is genuinely thin, and
 *     the card says how thin rather than implying a confident picture.
 *   - It never claims a causal link to any outbreak. The risk items are
 *     phrased as conditions that may favour a problem, and weather does not
 *     feed the triage or surveillance engines at all — an outbreak signal
 *     comes from reports.
 *
 * PERFORMANCE: its own cached query on its own endpoint, so it can never
 * delay the charts around it, and the 30-minute staleTime means moving
 * between Trends and the rest of the official section costs nothing.
 */

/** Rows for the temperature range strip. Only days that actually have a
 *  temperature reading can be drawn. */
function temperatureDays(daily: DailyEnvironment[]): DailyEnvironment[] {
  return daily.filter((d) => d.avg_temperature_c !== null)
}

function shortDate(iso: string, locale?: string): string {
  return new Date(iso).toLocaleDateString(locale, { day: 'numeric', month: 'short' })
}

export default function EnvironmentalTrendsCard() {
  const { t, i18n } = useTranslation()
  const { data, isPending, isError } = useOfficialEnvironmentalTrends()

  const tempDays = useMemo(() => (data ? temperatureDays(data.daily) : []), [data])

  // Scale the strip across the observed range rather than 0–50°C, so a
  // 4-degree swing is actually visible instead of a flat line.
  const tempScale = useMemo(() => {
    if (tempDays.length === 0) return null
    const lows = tempDays.map((d) => d.min_temperature_c ?? (d.avg_temperature_c as number))
    const highs = tempDays.map((d) => d.max_temperature_c ?? (d.avg_temperature_c as number))
    const min = Math.floor(Math.min(...lows))
    const max = Math.ceil(Math.max(...highs))
    // Guard the degenerate single-value case so the bars do not divide by zero.
    return { min, max, span: Math.max(1, max - min) }
  }, [tempDays])

  const rainDays = useMemo(
    () => (data ? data.daily.filter((d) => d.max_rainfall_mm !== null && d.max_rainfall_mm > 0) : []),
    [data],
  )

  return (
    <Card>
      <h2 className="section-heading">
        <Icon name="cloud" size={17} />
        {t('environmentTrends.heading')}
      </h2>
      <p className="section-hint">
        {data
          ? t('environmentTrends.intro', { days: data.window_days })
          : t('environmentTrends.introGeneric')}
      </p>

      {isPending && <p className="loading-text">{t('environmentTrends.loading')}</p>}

      {/* Weather is supporting context, never the point of this page — a
          failure here is reported as plainly as "no data", not as an
          alarming error banner beside real surveillance charts. */}
      {isError && <p className="section-hint">{t('environmentTrends.unavailable')}</p>}

      {/* The backend sets `unavailable_reason` for exactly one situation
          here — no observations on file for this jurisdiction — so this
          renders the translated wording rather than the backend's English
          string, which a Hindi or Telugu official would otherwise be shown
          untranslated. */}
      {data && data.unavailable_reason && (
        <p className="section-hint">{t('environmentTrends.noHistory')}</p>
      )}

      {data && !data.unavailable_reason && (
        <>
          {/* Coverage first, deliberately. An official should know how much
              of their jurisdiction this actually represents BEFORE reading
              anything into the numbers below it. */}
          <p className="environment-coverage">
            <Icon name="mapPin" size={14} />
            {data.jurisdiction_location_count !== null
              ? t('environmentTrends.coverage', {
                  observations: data.observation_count,
                  observed: data.observed_location_count,
                  total: data.jurisdiction_location_count,
                })
              : t('environmentTrends.coverageNationwide', {
                  observations: data.observation_count,
                  observed: data.observed_location_count,
                })}
          </p>

          {tempScale && tempDays.length > 0 && (
            <div className="environment-block">
              <h3 className="environment-subheading">{t('environmentTrends.temperatureHeading')}</h3>
              <div className="environment-range-strip">
                {tempDays.map((day) => {
                  const low = day.min_temperature_c ?? (day.avg_temperature_c as number)
                  const high = day.max_temperature_c ?? (day.avg_temperature_c as number)
                  const bottom = ((low - tempScale.min) / tempScale.span) * 100
                  const height = Math.max(3, ((high - low) / tempScale.span) * 100)
                  return (
                    <div
                      key={day.date}
                      className="environment-range-col"
                      title={t('environmentTrends.dayTooltip', {
                        date: shortDate(day.date, i18n.language),
                        low: Math.round(low),
                        high: Math.round(high),
                        locations: day.location_count,
                      })}
                    >
                      <span
                        className="environment-range-bar"
                        style={{ bottom: `${bottom}%`, height: `${height}%` }}
                      />
                    </div>
                  )
                })}
              </div>
              <div className="environment-range-axis">
                <span>{t('environmentTrends.degrees', { value: tempScale.min })}</span>
                <span>
                  {shortDate(tempDays[0].date, i18n.language)} – {shortDate(tempDays[tempDays.length - 1].date, i18n.language)}
                </span>
                <span>{t('environmentTrends.degrees', { value: tempScale.max })}</span>
              </div>
              {/* Said out loud, because a gap in this strip is meaningful and
                  a reader could otherwise mistake it for a flat stretch. */}
              <p className="section-hint">
                {t('environmentTrends.gapsNote', { days: tempDays.length })}
              </p>
            </div>
          )}

          {rainDays.length > 0 && (
            <div className="environment-block">
              <h3 className="environment-subheading">{t('environmentTrends.rainfallHeading')}</h3>
              <BarList
                items={rainDays.map((day) => ({
                  key: day.date,
                  label: shortDate(day.date, i18n.language),
                  value: Number((day.max_rainfall_mm as number).toFixed(1)),
                }))}
              />
              <p className="section-hint">{t('environmentTrends.rainfallNote')}</p>
            </div>
          )}

          {data.condition_distribution.length > 0 && (
            <div className="environment-block">
              <h3 className="environment-subheading">{t('environmentTrends.conditionsHeading')}</h3>
              <BarList
                items={data.condition_distribution.map((c) => ({
                  key: c.condition,
                  label: c.condition,
                  value: c.count,
                }))}
              />
            </div>
          )}

          <div className="environment-block">
            <h3 className="environment-subheading">{t('environmentTrends.riskHeading')}</h3>
            {data.risk_trends.length === 0 ? (
              <p className="section-hint">{t('environmentTrends.noRisks')}</p>
            ) : (
              <ul className="environment-risk-list">
                {data.risk_trends.map((risk) => (
                  <li key={risk.code} className="environment-risk-item">
                    <div className="environment-risk-head">
                      <h4>
                        {/* Translate by stable code where a translation
                            exists; fall back to the backend's own text so a
                            risk added server-side never silently vanishes. */}
                        {t(`weatherRisks.item.${risk.code}.title`, { defaultValue: risk.title })}
                      </h4>
                      <span className="environment-risk-meta">
                        {t('environmentTrends.riskPrevalence', {
                          days: risk.days_present,
                          locations: risk.location_count,
                        })}
                      </span>
                    </div>
                    <p className="environment-risk-message">
                      {t(`weatherRisks.item.${risk.code}.message`, { defaultValue: risk.message })}
                    </p>
                    <p className="environment-risk-window">
                      {t('environmentTrends.riskWindow', {
                        first: shortDate(risk.first_seen, i18n.language),
                        last: shortDate(risk.last_seen, i18n.language),
                      })}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <p className="disclaimer-text">{t('environmentTrends.disclaimer')}</p>
        </>
      )}
    </Card>
  )
}
