import { Suspense } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'

import ErrorBoundary from './components/ErrorBoundary'
import Layout from './components/Layout'
import ProtectedRoute from './components/ProtectedRoute'
import RoleRoute from './components/RoleRoute'
import RouteFallback from './components/RouteFallback'
import { AuthProvider, useAuth } from './context/AuthContext'
import LoginPage from './pages/LoginPage'
// Every route page below is a preloadable code-split chunk; see routes.ts for
// what is split, what deliberately is not, and why splitting alone would have
// made navigation worse rather than better.
import {
  AccountStatusPage,
  AdminApplicationsPage,
  AnimalFormPage,
  AnimalsListPage,
  FarmerDashboard,
  FinishSetupPage,
  HerdFormPage,
  HerdsListPage,
  HistoryPage,
  MyProfilePage,
  MyReportsPage,
  NoAccessPage,
  OfficialAlertDetailPage,
  OfficialAlertsPage,
  OfficialDashboardPage,
  OfficialEscalationDetailPage,
  OfficialEscalationsPage,
  OfficialGeospatialRiskPage,
  OfficialTrendsPage,
  ParaVetCaseDetailPage,
  ParaVetDashboardPage,
  ReportDetailPage,
  ReportHealthIssue,
  ReportResult,
  SignupPage,
  VetCaseDetailPage,
  VetDashboardPage,
} from './routes'
import { postAuthPath } from './utils/roleHome'

const _FARMER_LIKE = ['FARMER'] as const
const _VET = ['VETERINARIAN'] as const
const _PARA_VET = ['PARA_VET'] as const
const _OFFICIAL = ['OFFICIAL'] as const
// PHASE 2 (2026), item 6: ADMIN is a real, separate role from OFFICIAL —
// never publicly selectable at signup (see RoleCoverageFields/SignupPage,
// neither of which ever offers it), so this allow-list is reachable only
// by an account provisioned directly at the database level.
const _ADMIN = ['ADMIN'] as const
// MAJOR PHASE 1, section B: the unified animal/herd history timeline is
// read by a farmer (their own animals/herds) and by a veterinarian/para-vet
// (professional access to any animal/herd) — but never by an official, who
// only ever sees aggregate/non-identifying surveillance data (see
// animal_service.get_animal_for_viewer's OFFICIAL-denied branch). A
// dedicated allow-list, distinct from the three single-role groups above,
// since this is the one route shared across exactly these roles.
const _HISTORY_VIEWERS = ['FARMER', 'VETERINARIAN', 'PARA_VET'] as const

// Role-aware landing spot for "/", used after login and for any unmatched
// path — a veterinarian has no use for the farmer dashboard, and vice
// versa. See utils/roleHome.ts.
function RoleHome() {
  const { profile, loading, profileLoading, session } = useAuth()
  // PHASE 1 BUG FIX (item 2): don't redirect on an incomplete read. While
  // the session/profile fetch is still in flight this used to send an
  // authenticated user with a real profile to /no-access for a moment
  // (roleHomePath(undefined)) before correcting itself once the profile
  // arrived — a visible wrong-page flash on every login and refresh.
  if (loading || (session && profileLoading)) return null
  // PHASE 2 (2026), item 5: a PENDING/REJECTED professional's "home" is the
  // account-status page, never their (nonexistent) dashboard — see
  // postAuthPath.
  return <Navigate to={postAuthPath(profile)} replace />
}

/**
 * Routes, wrapped so a failure in one of them cannot take down the whole
 * application.
 *
 * The ERROR boundary and the SUSPENSE boundary do different jobs and both
 * are needed: Suspense handles a chunk that is still arriving, the error
 * boundary handles one that failed to arrive. Without the latter, a rejected
 * lazy import throws straight past Suspense to the root and React unmounts
 * everything — a blank white page with no message, which is exactly what
 * users were hitting on a first navigation.
 *
 * Keyed on the pathname so navigating elsewhere clears a caught error rather
 * than stranding the user on it.
 */
function AppRoutes() {
  const location = useLocation()
  return (
    <ErrorBoundary resetKey={location.pathname}>
      {/* OUTER Suspense: catches only the four unauthenticated/account
          routes below, which render outside Layout and so have no inner
          boundary of their own. Every authenticated route suspends inside
          Layout instead, where the header and nav stay on screen — see
          Layout.tsx. */}
      <Suspense fallback={<RouteFallback />}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignupPage />} />
          <Route path="/finish-setup" element={<FinishSetupPage />} />
          <Route path="/account-status" element={<AccountStatusPage />} />

          <Route element={<ProtectedRoute />}>
            <Route element={<Layout />}>
              <Route element={<RoleRoute allow={[..._FARMER_LIKE]} />}>
                <Route path="/dashboard" element={<FarmerDashboard />} />
                <Route path="/report" element={<ReportHealthIssue />} />
                <Route path="/report/result" element={<ReportResult />} />
                <Route path="/reports" element={<MyReportsPage />} />
                <Route path="/reports/:reportId" element={<ReportDetailPage />} />

                <Route path="/animals" element={<AnimalsListPage />} />
                <Route path="/animals/new" element={<AnimalFormPage />} />
                <Route path="/animals/:animalId/edit" element={<AnimalFormPage />} />

                <Route path="/herds" element={<HerdsListPage />} />
                <Route path="/herds/new" element={<HerdFormPage />} />
                <Route path="/herds/:herdId/edit" element={<HerdFormPage />} />
              </Route>

              <Route element={<RoleRoute allow={[..._VET]} />}>
                <Route path="/vet/cases" element={<VetDashboardPage />} />
                <Route path="/vet/cases/:reportId" element={<VetCaseDetailPage />} />
              </Route>

              <Route element={<RoleRoute allow={[..._PARA_VET]} />}>
                <Route path="/para-vet/cases" element={<ParaVetDashboardPage />} />
                <Route path="/para-vet/cases/:reportId" element={<ParaVetCaseDetailPage />} />
              </Route>

              <Route element={<RoleRoute allow={[..._HISTORY_VIEWERS]} />}>
                <Route path="/animals/:animalId/history" element={<HistoryPage kind="animal" />} />
                <Route path="/herds/:herdId/history" element={<HistoryPage kind="herd" />} />
              </Route>

              <Route element={<RoleRoute allow={[..._OFFICIAL]} />}>
                <Route path="/official/dashboard" element={<OfficialDashboardPage />} />
                <Route path="/official/alerts" element={<OfficialAlertsPage />} />
                <Route path="/official/alerts/:alertId" element={<OfficialAlertDetailPage />} />
                <Route path="/official/escalations" element={<OfficialEscalationsPage />} />
                <Route path="/official/escalations/:escalationId" element={<OfficialEscalationDetailPage />} />
                <Route path="/official/trends" element={<OfficialTrendsPage />} />
                <Route path="/official/geospatial-risk" element={<OfficialGeospatialRiskPage />} />
              </Route>

              <Route element={<RoleRoute allow={[..._ADMIN]} />}>
                <Route path="/admin/applications" element={<AdminApplicationsPage />} />
              </Route>

              <Route path="/no-access" element={<NoAccessPage />} />
              <Route path="/profile" element={<MyProfilePage />} />
            </Route>
          </Route>

          <Route path="/" element={<RoleHome />} />
          <Route path="*" element={<RoleHome />} />
        </Routes>
      </Suspense>
    </ErrorBoundary>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <AppRoutes />
    </AuthProvider>
  )
}
