import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient } from '../api/apiClient'
import AlertComponent from '../components/Alert'
import BarList from '../components/BarList'
import Card from '../components/Card'
import EmptyState from '../components/EmptyState'
import EnvironmentalContextCard from '../components/EnvironmentalContextCard'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import TimeSeriesChart from '../components/TimeSeriesChart'
import { URGENCY_COLOR } from '../components/UrgencyBadge'
import type { TrendsData } from '../types'
import { symptomLabel } from '../utils/symptomLabels'

const SEVERITY_COLOR: Record<string, string> = {
  ...URGENCY_COLOR,
  UNKNOWN: '#8b9990',
}

const SEVERITY_ORDER = ['URGENT', 'HIGH', 'MEDIUM', 'LOW', 'UNKNOWN']

/**
 * Community-level trends & analytics: reports over time, severity mix, most
 * common symptoms, affected animal types, and a location-based (not
 * map-based — see location_distribution's clean grouping instead of a
 * fake/inaccurate map, per the brief) breakdown. Deliberately practical: a
 * handful of readable charts, not an overloaded analytics suite.
 */
export default function OfficialTrendsPage() {
  const { t } = useTranslation()
  const [trends, setTrends] = useState<TrendsData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    apiClient
      .get<TrendsData>('/official/trends')
      .then((data) => {
        if (!cancelled) setTrends(data)
      })
      .catch(() => {
        if (!cancelled) setError(t('officialTrends.loadError'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [t])

  return (
    <div className="page">
      <PageHeader
        title={t('officialTrends.heading')}
        description={trends ? t('officialTrends.description', { days: trends.window_days }) : undefined}
      />

      {loading && <p className="loading-text">{t('common.loading')}</p>}
      {error && <AlertComponent variant="error">{error}</AlertComponent>}

      {trends && (
        <>
          <Card>
            <h2 className="section-heading">
              <Icon name="trendingUp" size={17} />
              {t('officialTrends.reportsOverTimeHeading')}
            </h2>
            {trends.reports_over_time.every((d) => d.count === 0) ? (
              <p className="section-hint">{t('officialTrends.noReportsWindow')}</p>
            ) : (
              <TimeSeriesChart data={trends.reports_over_time} />
            )}
          </Card>

          <div className="form-row">
            <Card>
              <h2 className="section-heading">
                <Icon name="alertTriangle" size={17} />
                {t('officialTrends.severityHeading')}
              </h2>
              {trends.severity_distribution.length === 0 ? (
                <p className="section-hint">{t('officialTrends.noReportsWindow')}</p>
              ) : (
                <BarList
                  items={[...trends.severity_distribution]
                    .sort((a, b) => SEVERITY_ORDER.indexOf(a.level) - SEVERITY_ORDER.indexOf(b.level))
                    .map((s) => ({
                      key: s.level,
                      label: s.level === 'UNKNOWN' ? t('officialTrends.notEvaluated') : s.level,
                      value: s.count,
                      color: SEVERITY_COLOR[s.level] ?? SEVERITY_COLOR.UNKNOWN,
                    }))}
                />
              )}
            </Card>

            <Card>
              <h2 className="section-heading">
                <Icon name="animal" size={17} />
                {t('officialTrends.animalTypesHeading')}
              </h2>
              {trends.animal_type_distribution.length === 0 ? (
                <p className="section-hint">{t('officialTrends.noReportsWindow')}</p>
              ) : (
                <BarList
                  items={[...trends.animal_type_distribution]
                    .sort((a, b) => b.count - a.count)
                    .map((a) => ({ key: a.animal_type, label: a.animal_type, value: a.count }))}
                />
              )}
            </Card>
          </div>

          <Card>
            <h2 className="section-heading">
              <Icon name="activity" size={17} />
              {t('officialTrends.topSymptomsHeading')}
            </h2>
            {trends.top_symptoms.length === 0 ? (
              <p className="section-hint">{t('officialTrends.noSymptomsWindow')}</p>
            ) : (
              <BarList
                items={trends.top_symptoms.map((s) => ({ key: s.code, label: symptomLabel(t, s.code), value: s.count }))}
              />
            )}
          </Card>

          {/* FINAL REMAINING FIXES pass, feature change: weather moved here
              from a standalone Farmer-facing card (removed — see
              FarmerDashboard.tsx) to where the problem statement actually
              asks for it: as surveillance/decision-support context sitting
              alongside disease/report trends, not a decorative widget. Its
              own endpoint (/official/trends/weather) and this component's
              existing independent fetch/loading/error handling mean a
              slow or unreachable weather provider can only ever affect this
              one card — every chart above and below it already rendered
              from /official/trends by the time this resolves. */}
          <EnvironmentalContextCard
            endpoint="/official/trends/weather"
            disclaimerKey="weather.surveillanceDisclaimer"
          />

          <Card>
            <h2 className="section-heading">
              <Icon name="mapPin" size={17} />
              {t('officialTrends.byLocationHeading')}
            </h2>
            <p className="section-hint">{t('officialTrends.byLocationHint')}</p>
            {trends.location_distribution.length === 0 ? (
              <EmptyState icon="mapPin" title={t('officialTrends.noLocationData')} />
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>{t('officialTrends.colRank')}</th>
                      <th>{t('officialTrends.colLocation')}</th>
                      <th>{t('officialTrends.colReports')}</th>
                      <th>{t('officialTrends.colHighUrgent')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {trends.location_distribution.map((lc, i) => (
                      <tr key={lc.location.id}>
                        <td data-label={t('officialTrends.colRank')}>
                          <span className="location-rank">{i + 1}</span>
                        </td>
                        <td data-label={t('officialTrends.colLocation')}>
                          {lc.location.village}, {lc.location.district}, {lc.location.state}
                        </td>
                        <td data-label={t('officialTrends.colReports')}>{lc.report_count}</td>
                        <td data-label={t('officialTrends.colHighUrgent')}>{lc.high_urgent_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <p className="page-footnote">
            {t('officialTrends.footnotePrefix')} <Link to="/official/alerts">{t('officialTrends.reviewAlerts')}</Link>.
          </p>
        </>
      )}
    </div>
  )
}
