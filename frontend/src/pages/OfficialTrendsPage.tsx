import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { apiClient } from '../api/apiClient'
import AlertComponent from '../components/Alert'
import BarList from '../components/BarList'
import Card from '../components/Card'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import TimeSeriesChart from '../components/TimeSeriesChart'
import { URGENCY_COLOR } from '../components/UrgencyBadge'
import type { TrendsData } from '../types'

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
        if (!cancelled) setError('Could not load trends. Please check your connection and try again.')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <div className="page">
      <PageHeader
        title="Trends & analytics"
        description={trends ? `Community-level patterns over the last ${trends.window_days} days.` : undefined}
      />

      {loading && <p className="loading-text">Loading…</p>}
      {error && <AlertComponent variant="error">{error}</AlertComponent>}

      {trends && (
        <>
          <Card>
            <h2 className="section-heading">
              <Icon name="trendingUp" size={17} />
              Reports over time
            </h2>
            {trends.reports_over_time.every((d) => d.count === 0) ? (
              <p className="section-hint">No reports in this window yet.</p>
            ) : (
              <TimeSeriesChart data={trends.reports_over_time} />
            )}
          </Card>

          <div className="form-row">
            <Card>
              <h2 className="section-heading">
                <Icon name="alertTriangle" size={17} />
                Severity distribution
              </h2>
              {trends.severity_distribution.length === 0 ? (
                <p className="section-hint">No reports in this window yet.</p>
              ) : (
                <BarList
                  items={[...trends.severity_distribution]
                    .sort((a, b) => SEVERITY_ORDER.indexOf(a.level) - SEVERITY_ORDER.indexOf(b.level))
                    .map((s) => ({
                      key: s.level,
                      label: s.level === 'UNKNOWN' ? 'Not evaluated' : s.level,
                      value: s.count,
                      color: SEVERITY_COLOR[s.level] ?? SEVERITY_COLOR.UNKNOWN,
                    }))}
                />
              )}
            </Card>

            <Card>
              <h2 className="section-heading">
                <Icon name="animal" size={17} />
                Animal types affected
              </h2>
              {trends.animal_type_distribution.length === 0 ? (
                <p className="section-hint">No reports in this window yet.</p>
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
              Top reported symptoms
            </h2>
            {trends.top_symptoms.length === 0 ? (
              <p className="section-hint">No symptoms reported in this window yet.</p>
            ) : (
              <BarList items={trends.top_symptoms.map((s) => ({ key: s.code, label: s.code, value: s.count }))} />
            )}
          </Card>

          <Card>
            <h2 className="section-heading">
              <Icon name="mapPin" size={17} />
              By location
            </h2>
            <p className="section-hint">
              Grouped by the same village/district/state records used across the app — not a map, so
              accuracy never depends on coordinates the reference data doesn&apos;t reliably have.
            </p>
            {trends.location_distribution.length === 0 ? (
              <EmptyState icon="mapPin" title="No location data yet" />
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Location</th>
                      <th>Reports</th>
                      <th>High / urgent</th>
                    </tr>
                  </thead>
                  <tbody>
                    {trends.location_distribution.map((lc, i) => (
                      <tr key={lc.location.id}>
                        <td data-label="#">
                          <span className="location-rank">{i + 1}</span>
                        </td>
                        <td data-label="Location">
                          {lc.location.village}, {lc.location.district}, {lc.location.state}
                        </td>
                        <td data-label="Reports">{lc.report_count}</td>
                        <td data-label="High / urgent">{lc.high_urgent_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <p className="page-footnote">
            Looking for what&apos;s driving these numbers? <Link to="/official/alerts">Review active alerts</Link>.
          </p>
        </>
      )}
    </div>
  )
}
