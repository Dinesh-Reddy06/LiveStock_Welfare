import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { apiClient } from '../api/apiClient'
import Card from '../components/Card'
import Icon from '../components/Icon'
import StatCard from '../components/StatCard'
import { useAuth } from '../context/AuthContext'
import type { Animal, HealthReportListItem, Herd } from '../types'

export default function FarmerDashboard() {
  const { t } = useTranslation()
  const { profile } = useAuth()

  // Read-only counts for the stat tiles below, using existing endpoints (no
  // new backend routes beyond GET /health-reports/me). Purely additive to
  // this page — nothing else about auth/routing/data flow changes.
  const [animalCount, setAnimalCount] = useState<number | null>(null)
  const [herdCount, setHerdCount] = useState<number | null>(null)
  const [openCaseCount, setOpenCaseCount] = useState<number | null>(null)

  useEffect(() => {
    let cancelled = false
    async function loadCounts() {
      try {
        const [animals, herds, reports] = await Promise.all([
          apiClient.get<Animal[]>('/animals'),
          apiClient.get<Herd[]>('/herds'),
          apiClient.get<HealthReportListItem[]>('/health-reports/me'),
        ])
        if (cancelled) return
        setAnimalCount(animals.length)
        setHerdCount(herds.length)
        setOpenCaseCount(reports.filter((r) => r.status === 'UNDER_REVIEW' || r.status === 'INVESTIGATING').length)
      } catch {
        // Non-critical for this page — the stat tiles just show a dash if
        // this fails; the rest of the dashboard still works.
        if (!cancelled) {
          setAnimalCount(null)
          setHerdCount(null)
          setOpenCaseCount(null)
        }
      }
    }
    void loadCounts()
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <div className="page">
      <div>
        <h1>{t('dashboard.welcome', { name: profile?.full_name ?? '' })}</h1>
        <p className="page-header-description">
          Track your animals and herds, and report a health issue for early triage guidance.
        </p>
      </div>

      <div className="dashboard-hero">
        <Card className="dashboard-hero-card">
          <span className="dashboard-hero-icon">
            <Icon name="activity" size={26} />
          </span>
          <div>
            <h2>Notice something unusual?</h2>
            <p>
              Report symptoms in your animals or herd — you&apos;ll get an instant, explainable
              triage result and clear guidance on what to do next.
            </p>
          </div>
          <Link to="/report" className="button-link button-link-lg">
            <Icon name="report" size={18} />
            {t('nav.report')}
          </Link>
        </Card>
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
        <StatCard icon="activity" label="Open vet cases" value={openCaseCount ?? '—'} to="/reports" tone="primary" />
      </div>

      <Card>
        <h2 className="section-heading">
          <Icon name="shield" size={18} />
          How this system helps
        </h2>
        <div className="info-columns">
          <div>
            <h3>Individual triage</h3>
            <p>
              Every report you submit is checked against clear, explainable rules — never a
              black-box guess — to flag how urgently an animal may need veterinary attention.
            </p>
          </div>
          <div>
            <h3>Community early warning</h3>
            <p>
              Reports from farmers across your area are watched for unusual patterns, so
              outbreaks can be spotted and responded to earlier.
            </p>
          </div>
        </div>
        <p className="disclaimer-text">
          This system supports — but never replaces — a qualified veterinarian.
        </p>
      </Card>
    </div>
  )
}
