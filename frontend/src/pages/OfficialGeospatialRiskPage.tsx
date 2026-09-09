import { Suspense } from 'react'
import { useTranslation } from 'react-i18next'

import { useGeospatialRisk } from '../api/hooks'
import Alert from '../components/Alert'
import Card from '../components/Card'
import EmptyState from '../components/EmptyState'
import Icon from '../components/Icon'
// Code-split, and warmed in the background for officials specifically — see
// IndiaRiskMapLazy. Farmers, vets and para-vets never download it at all.
import { IndiaRiskMap } from '../components/IndiaRiskMapLazy'
import PageHeader from '../components/PageHeader'
import RouteFallback from '../components/RouteFallback'

/**
 * Geospatial risk: an India-wide map with National -> State -> District ->
 * Village drill-down, alongside the ranked district table.
 *
 * Both read the SAME payload from official_service.get_geospatial_risk, so
 * the picture and the numbers can never disagree. Colour comes from the
 * community surveillance engine's own alert classification — the map does
 * not compute a severity of its own (see utils/riskScale.ts).
 *
 * On honesty about coordinates: an earlier version of this page had no map
 * at all, because `locations` carried no latitude/longitude and inventing
 * them was rightly ruled out. That constraint has been lifted properly
 * rather than waived — states are drawn at published centroids, and villages
 * are drawn only where a real geocoded coordinate exists (weather lookups
 * persist them). Villages without one are listed, never placed.
 */
export default function OfficialGeospatialRiskPage() {
  const { t } = useTranslation()
  const { data, isPending, isError } = useGeospatialRisk()
  const loading = isPending
  const error = isError ? t('officialGeospatialRisk.loadError') : null

  return (
    <div className="page surveillance-map-page">
      <PageHeader
        title={t('officialGeospatialRisk.heading')}
        description={data ? t('officialGeospatialRisk.description', { days: data.window_days }) : undefined}
      />

      {loading && <p className="loading-text">{t('common.loading')}</p>}
      {error && <Alert variant="error">{error}</Alert>}

      {data && (
        <>
          {!data.has_coordinates && (
            <Alert variant="info">{t('officialGeospatialRisk.coordinatesPending')}</Alert>
          )}

          <Card>
            <h2 className="section-heading">
              <Icon name="mapPin" size={17} />
              {t('officialGeospatialRisk.mapHeading')}
            </h2>
            {/* A shaped placeholder rather than the word "Loading" — the card
                around it keeps its height, so the page below does not jump
                when the map arrives. Usually not seen at all: the official
                route preloader warms this chunk during idle time. */}
            <Suspense fallback={<RouteFallback />}>
              <IndiaRiskMap data={data} />
            </Suspense>
          </Card>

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
