import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { useAnimals, useHerds, useMyReports } from '../api/hooks'
import Card from '../components/Card'
import FarmerWeatherCard from '../components/FarmerWeatherCard'
import Icon from '../components/Icon'
import StatCard from '../components/StatCard'
import WeatherHealthRisksCard from '../components/WeatherHealthRisksCard'
import { useAuth } from '../context/AuthContext'

// A report the farmer is still waiting on a professional for.
const OPEN_CASE_STATUSES = ['UNDER_REVIEW', 'INVESTIGATING']

export default function FarmerDashboard() {
  const { t } = useTranslation()
  const { profile } = useAuth()

  // The three stat tiles read the same cached lists that /animals, /herds and
  // /reports render, so opening this dashboard after visiting any of those
  // pages costs no requests at all — and the counts are never stale relative
  // to the list the farmer just looked at. The static content below paints
  // immediately either way; only the numbers wait.
  const animals = useAnimals()
  const herds = useHerds()
  const reports = useMyReports()

  const animalCount = animals.data?.length ?? null
  const herdCount = herds.data?.length ?? null
  const openCaseCount =
    reports.data?.filter((r) => OPEN_CASE_STATUSES.includes(r.status)).length ?? null

  return (
    <div className="page farmer-dashboard-page">
      <div>
        <h1>{t('dashboard.welcome', { name: profile?.full_name ?? '' })}</h1>
        <p className="page-header-description">{t('dashboard.subheading')}</p>
      </div>

      <div className="dashboard-hero">
        <Card className="dashboard-hero-card">
          <span className="dashboard-hero-icon">
            <Icon name="activity" size={26} />
          </span>
          <div>
            <h2>{t('dashboard.noticeTitle')}</h2>
            <p>{t('dashboard.noticeBody')}</p>
          </div>
          <Link to="/report" className="button-link button-link-lg">
            <Icon name="report" size={18} />
            {t('nav.report')}
          </Link>
        </Card>
      </div>

      {/* Weather lives HERE and nowhere else in the farmer experience: not
          on the report form, not on a report's detail page. Both cards read
          one shared cached query, and neither can block the dashboard —
          a slow or unreachable weather provider degrades these two cards
          alone. */}
      <div className="weather-section">
        <FarmerWeatherCard />
        <WeatherHealthRisksCard />
      </div>

      <div className="stat-card-grid">
        <StatCard
          icon="animal"
          label={t('nav.animals')}
          value={animalCount ?? '—'}
          to="/animals"
          tone="primary"
        />
        <StatCard icon="herd" label={t('nav.herds')} value={herdCount ?? '—'} to="/herds" tone="accent" />
        <StatCard icon="activity" label={t('dashboard.openVetCases')} value={openCaseCount ?? '—'} to="/reports" tone="primary" />
      </div>

      <Card>
        <h2 className="section-heading">
          <Icon name="shield" size={18} />
          {t('dashboard.howItHelps')}
        </h2>
        <div className="info-columns">
          <div>
            <h3>{t('dashboard.individualTriageTitle')}</h3>
            <p>{t('dashboard.individualTriageBody')}</p>
          </div>
          <div>
            <h3>{t('dashboard.communityTitle')}</h3>
            <p>{t('dashboard.communityBody')}</p>
          </div>
        </div>
        <p className="disclaimer-text">{t('dashboard.disclaimer')}</p>
      </Card>
    </div>
  )
}
