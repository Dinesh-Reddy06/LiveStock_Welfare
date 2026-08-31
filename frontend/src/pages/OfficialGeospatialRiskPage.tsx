import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiClient } from '../api/apiClient'
import Alert from '../components/Alert'
import Card from '../components/Card'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
import PageHeader from '../components/PageHeader'
import type { GeospatialRiskData } from '../types'

/**
 * req #17 (Geospatial Risk Mapping): geography used as health-risk
 * intelligence — a ranked village -> block -> district hierarchy built from
 * real report/alert activity (see official_service.get_geospatial_risk).
 *
 * Deliberately NOT a map: this deployment's `locations` rows have no
 * reliably-populated latitude/longitude (confirmed empty on the live
 * database), and Requirements Lock V2 section 17 is explicit that a map or
 * coordinates must never be fabricated when real ones don't exist. A ranked
 * table/drill-down is the honest way to give the same decision support
 * (which areas need attention first) without pretending to have geodata
 * this deployment doesn't have.
 */
export default function OfficialGeospatialRiskPage() {
  const { t } = useTranslation()
  const [data, setData] = useState<GeospatialRiskData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    apiClient
      .get<GeospatialRiskData>('/official/geospatial-risk')
      .then((result) => {
        if (!cancelled) setData(result)
      })
      .catch(() => {
        if (!cancelled) setError(t('officialGeospatialRisk.loadError'))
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
        title={t('officialGeospatialRisk.heading')}
        description={data ? t('officialGeospatialRisk.description', { days: data.window_days }) : undefined}
      />

      {loading && <p className="loading-text">{t('common.loading')}</p>}
      {error && <Alert variant="error">{error}</Alert>}

      {data && (
        <>
          <Alert variant="info">{t('officialGeospatialRisk.noMapExplanation')}</Alert>

          {data.districts.length === 0 ? (
            <EmptyState
              icon="mapPin"
              title={t('officialGeospatialRisk.emptyTitle')}
              description={t('officialGeospatialRisk.emptyDescription')}
            />
          ) : (
            <>
              <Card>
                <h2 className="section-heading">
                  <Icon name="mapPin" size={17} />
                  {t('officialGeospatialRisk.districtsHeading')}
                </h2>
                <p className="section-hint">{t('officialGeospatialRisk.districtsHint')}</p>
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>{t('officialGeospatialRisk.colRank')}</th>
                        <th>{t('officialGeospatialRisk.colDistrict')}</th>
                        <th>{t('officialGeospatialRisk.colRiskScore')}</th>
                        <th>{t('officialGeospatialRisk.colReports')}</th>
                        <th>{t('officialGeospatialRisk.colHighUrgent')}</th>
                        <th>{t('officialGeospatialRisk.colActiveAlerts')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.districts.map((d) => (
                        <tr key={d.district}>
                          <td data-label={t('officialGeospatialRisk.colRank')}>
                            <span className="location-rank">{d.rank}</span>
                          </td>
                          <td data-label={t('officialGeospatialRisk.colDistrict')}>{d.district}</td>
                          <td data-label={t('officialGeospatialRisk.colRiskScore')}>{d.risk_score.toFixed(1)}</td>
                          <td data-label={t('officialGeospatialRisk.colReports')}>{d.report_count}</td>
                          <td data-label={t('officialGeospatialRisk.colHighUrgent')}>{d.high_urgent_count}</td>
                          <td data-label={t('officialGeospatialRisk.colActiveAlerts')}>{d.active_alert_count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>

              <Card>
                <h2 className="section-heading">
                  <Icon name="activity" size={17} />
                  {t('officialGeospatialRisk.drilldownHeading')}
                </h2>
                <p className="section-hint">{t('officialGeospatialRisk.drilldownHint')}</p>
                {data.districts.map((d) => (
                  <details key={d.district} className="geospatial-district-detail">
                    <summary>
                      {d.district} — {t('officialGeospatialRisk.blocksCount', { count: d.blocks.length })}
                    </summary>
                    {d.blocks.length === 0 ? (
                      <p className="section-hint">{t('officialGeospatialRisk.noBlockData')}</p>
                    ) : (
                      <div className="table-wrap">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>{t('officialGeospatialRisk.colBlock')}</th>
                              <th>{t('officialGeospatialRisk.colRiskScore')}</th>
                              <th>{t('officialGeospatialRisk.colReports')}</th>
                              <th>{t('officialGeospatialRisk.colHighUrgent')}</th>
                              <th>{t('officialGeospatialRisk.colActiveAlerts')}</th>
                            </tr>
                          </thead>
                          <tbody>
                            {d.blocks.map((b) => (
                              <tr key={b.block ?? '—'}>
                                <td data-label={t('officialGeospatialRisk.colBlock')}>
                                  {b.block ?? t('officialGeospatialRisk.noBlockLabel')}
                                </td>
                                <td data-label={t('officialGeospatialRisk.colRiskScore')}>{b.risk_score.toFixed(1)}</td>
                                <td data-label={t('officialGeospatialRisk.colReports')}>{b.report_count}</td>
                                <td data-label={t('officialGeospatialRisk.colHighUrgent')}>{b.high_urgent_count}</td>
                                <td data-label={t('officialGeospatialRisk.colActiveAlerts')}>{b.active_alert_count}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                    {d.blocks.map(
                      (b) =>
                        b.villages.length > 0 && (
                          <details key={`${d.district}-${b.block ?? 'none'}`} className="geospatial-block-detail">
                            <summary>
                              {b.block ?? t('officialGeospatialRisk.noBlockLabel')} —{' '}
                              {t('officialGeospatialRisk.villagesCount', { count: b.villages.length })}
                            </summary>
                            <div className="table-wrap">
                              <table className="data-table">
                                <thead>
                                  <tr>
                                    <th>{t('officialGeospatialRisk.colVillage')}</th>
                                    <th>{t('officialGeospatialRisk.colRiskScore')}</th>
                                    <th>{t('officialGeospatialRisk.colReports')}</th>
                                    <th>{t('officialGeospatialRisk.colHighUrgent')}</th>
                                    <th>{t('officialGeospatialRisk.colActiveAlerts')}</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {b.villages.map((v) => (
                                    <tr key={v.village}>
                                      <td data-label={t('officialGeospatialRisk.colVillage')}>{v.village}</td>
                                      <td data-label={t('officialGeospatialRisk.colRiskScore')}>{v.risk_score.toFixed(1)}</td>
                                      <td data-label={t('officialGeospatialRisk.colReports')}>{v.report_count}</td>
                                      <td data-label={t('officialGeospatialRisk.colHighUrgent')}>{v.high_urgent_count}</td>
                                      <td data-label={t('officialGeospatialRisk.colActiveAlerts')}>{v.active_alert_count}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </details>
                        ),
                    )}
                  </details>
                ))}
              </Card>
            </>
          )}
        </>
      )}
    </div>
  )
}
