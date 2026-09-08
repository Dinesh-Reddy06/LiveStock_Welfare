import { Suspense, useEffect, useState } from 'react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { useAuth } from '../context/AuthContext'
import { ROLE_ROUTE_CHUNKS } from '../routes'
import { preloadWhenIdle } from '../utils/lazyRoute'
import { roleHomePath } from '../utils/roleHome'
import Icon, { type IconName } from './Icon'
import LanguageSwitcher from './LanguageSwitcher'
import NotificationBell from './NotificationBell'
import OfflineSyncStatus from './OfflineSyncStatus'
import RouteFallback from './RouteFallback'

interface NavItem {
  to: string
  labelKey: string
  icon: IconName
}

const FARMER_NAV_ITEMS: NavItem[] = [
  { to: '/dashboard', labelKey: 'nav.dashboard', icon: 'dashboard' },
  { to: '/report', labelKey: 'nav.report', icon: 'report' },
  { to: '/reports', labelKey: 'nav.myReports', icon: 'activity' },
  { to: '/animals', labelKey: 'nav.animals', icon: 'animal' },
  { to: '/herds', labelKey: 'nav.herds', icon: 'herd' },
  { to: '/profile', labelKey: 'nav.profile', icon: 'user' },
]

// A veterinarian's UI is deliberately a different, much smaller nav — no
// animal/herd/report-submission links, since those are farmer-only
// concepts (and the backend would reject a vet's attempt to use them
// anyway).
const VET_NAV_ITEMS: NavItem[] = [
  { to: '/vet/cases', labelKey: 'nav.vetCases', icon: 'stethoscope' },
  { to: '/profile', labelKey: 'nav.profile', icon: 'user' },
]

// MAJOR PHASE 1, section A: a para-vet's nav is deliberately just as small
// as a vet's — their case queue plus profile. They have no report-submission
// or animal/herd-management concepts of their own (those stay farmer-only),
// and diagnostics/escalation actions are veterinarian-only, so no extra nav
// entries are needed for those either.
const PARA_VET_NAV_ITEMS: NavItem[] = [
  { to: '/para-vet/cases', labelKey: 'nav.paraVetCases', icon: 'stethoscope' },
  { to: '/profile', labelKey: 'nav.profile', icon: 'user' },
]

// An official's UI is community-level surveillance only — no
// animal/herd/report-submission or individual-case links, since those are
// farmer/vet concepts (and the backend would reject an official's attempt
// to use them anyway; see require_role in app/routers/official.py).
const OFFICIAL_NAV_ITEMS: NavItem[] = [
  { to: '/official/dashboard', labelKey: 'nav.officialDashboard', icon: 'dashboard' },
  { to: '/official/alerts', labelKey: 'nav.alerts', icon: 'bell' },
  { to: '/official/escalations', labelKey: 'nav.escalations', icon: 'alertTriangle' },
  { to: '/official/trends', labelKey: 'nav.trends', icon: 'trendingUp' },
  { to: '/official/geospatial-risk', labelKey: 'nav.geospatialRisk', icon: 'mapPin' },
  { to: '/profile', labelKey: 'nav.profile', icon: 'user' },
]

// A role this frontend has no dedicated section for (see NoAccessPage) —
// only the profile link, so the nav never shows a link the current role
// isn't allowed to open.
const MINIMAL_NAV_ITEMS: NavItem[] = [{ to: '/profile', labelKey: 'nav.profile', icon: 'user' }]

export default function Layout() {
  const { t } = useTranslation()
  const { profile, signOut } = useAuth()
  const location = useLocation()
  const [drawerOpen, setDrawerOpen] = useState(false)

  const navItems =
    profile?.role === 'VETERINARIAN'
      ? VET_NAV_ITEMS
      : profile?.role === 'PARA_VET'
        ? PARA_VET_NAV_ITEMS
        : profile?.role === 'FARMER'
          ? FARMER_NAV_ITEMS
          : profile?.role === 'OFFICIAL'
            ? OFFICIAL_NAV_ITEMS
            : MINIMAL_NAV_ITEMS

  // Close the mobile drawer automatically whenever the route changes, so a
  // farmer tapping a nav link doesn't have to also tap the backdrop.
  useEffect(() => {
    setDrawerOpen(false)
  }, [location.pathname])

  // PERFORMANCE: warm this role's route chunks once the browser is idle.
  //
  // This is the other half of route-level code splitting (see routes.ts).
  // Splitting on its own would put a network round trip in front of every
  // navigation — precisely the stall this rebuild exists to remove. Warming
  // the chunks in the background after first paint means the code is
  // normally already in memory by the time a nav link is tapped, so the
  // navigation is synchronous and the Suspense fallback below is never seen.
  //
  // Bounded and polite: this role's own pages only, never another role's;
  // idle-time only, so it cannot compete with the data the visible page is
  // waiting for; skipped entirely on Data Saver or a 2G connection; and each
  // chunk is fetched at most once for the life of the tab. Keyed on the role
  // rather than on `profile`, so a profile refresh does not re-run it.
  const role = profile?.role
  useEffect(() => {
    if (!role) return
    return preloadWhenIdle(ROLE_ROUTE_CHUNKS[role] ?? [])
  }, [role])

  function isActive(to: string) {
    return location.pathname === to || location.pathname.startsWith(`${to}/`)
  }

  const navLinks = (
    <nav className="app-nav" aria-label="Primary">
      {navItems.map((item) => (
        <Link
          key={item.to}
          to={item.to}
          className={`app-nav-link${isActive(item.to) ? ' app-nav-link-active' : ''}`}
          aria-current={isActive(item.to) ? 'page' : undefined}
        >
          <Icon name={item.icon} size={19} />
          {t(item.labelKey)}
        </Link>
      ))}
    </nav>
  )

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link">
        {t('app.skipToContent')}
      </a>

      <header className="app-header">
        <div className="app-header-start">
          <button
            type="button"
            className="app-drawer-toggle"
            aria-label="Open navigation menu"
            aria-expanded={drawerOpen}
            onClick={() => setDrawerOpen(true)}
          >
            <Icon name="menu" size={22} />
          </button>
          <Link to={roleHomePath(profile?.role)} className="app-title">
            <span className="app-title-mark" aria-hidden="true">
              <Icon name="shield" size={20} />
            </span>
            {t('app.title')}
          </Link>
        </div>
        <div className="app-header-actions">
          <NotificationBell />
          <LanguageSwitcher />
          {profile && (
            <Link to="/profile" className="app-header-user">
              <Icon name="user" size={14} />
              {profile.full_name}
            </Link>
          )}
          <button type="button" className="button-ghost" onClick={() => void signOut()}>
            <Icon name="logout" size={16} />
            {t('nav.signOut')}
          </button>
        </div>
      </header>

      <OfflineSyncStatus />

      <div className="app-body">
        <aside className="app-sidebar">{navLinks}</aside>

        {drawerOpen && (
          <div className="app-drawer-backdrop" onClick={() => setDrawerOpen(false)} aria-hidden="true" />
        )}
        <aside className={`app-drawer${drawerOpen ? ' app-drawer-open' : ''}`}>
          <div className="app-drawer-header">
            <span className="app-title">
              <span className="app-title-mark" aria-hidden="true">
                <Icon name="shield" size={18} />
              </span>
              {t('app.title')}
            </span>
            <button
              type="button"
              className="app-drawer-toggle"
              aria-label="Close navigation menu"
              onClick={() => setDrawerOpen(false)}
            >
              <Icon name="close" size={20} />
            </button>
          </div>
          {navLinks}
        </aside>

        <main className="app-main" id="main-content">
          <div className="app-main-inner">
            {/* The Suspense boundary sits HERE, inside the shell, rather than
                around the whole app. That placement is the difference between
                code splitting being invisible and it looking like the
                full-page reload this rebuild set out to eliminate: the
                header, the nav and the page chrome all stay on screen, and
                only the content area shows a placeholder. In practice it is
                rarely reached at all, because the effect above has usually
                already warmed the chunk. */}
            <Suspense fallback={<RouteFallback />}>
              <Outlet />
            </Suspense>
          </div>
        </main>
      </div>
    </div>
  )
}
