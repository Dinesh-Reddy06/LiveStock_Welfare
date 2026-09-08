/**
 * ============================================================================
 * BISECT BUILD — ROUTE CODE SPLITTING IS TEMPORARILY DISABLED
 * ============================================================================
 *
 * This is a DIAGNOSTIC, not a fix. Every route page below is now a STATIC
 * import, so the application contains no dynamic route imports at all and
 * `React.lazy` is not used anywhere.
 *
 * What this tests: whether the `Cannot read properties of null (reading
 * 'useContext')` failure on a first client-side navigation is caused by the
 * lazy-loading machinery.
 *
 *   - If the error DISAPPEARS  -> code splitting is the cause, and the fix
 *                                 belongs in how chunks are loaded.
 *   - If the error PERSISTS    -> code splitting is ruled out entirely, and
 *                                 the cause is in the session/provider/data
 *                                 layer.
 *
 * Note that this necessarily disables the idle route preloader too: it exists
 * only to warm lazy chunks, and there are none now. The two cannot be
 * separated in this experiment, and both are suspects, so a "disappears"
 * result means "one of these two", not "specifically lazy loading".
 *
 * NOTHING ELSE CHANGED. The exported names, the routing table in App.tsx, the
 * Suspense boundaries, the providers, and every page's own logic are all
 * untouched — a Suspense boundary around a component that never suspends
 * simply renders it, so App.tsx and Layout.tsx needed no edits.
 *
 * TO REVERT: restore this file and components/IndiaRiskMapLazy.ts from their
 * pre-bisect versions. No other file was modified.
 * ============================================================================
 */

// -- Farmer -----------------------------------------------------------------
export { default as FarmerDashboard } from './pages/FarmerDashboard'
export { default as ReportHealthIssue } from './pages/ReportHealthIssue'
export { default as ReportResult } from './pages/ReportResult'
export { default as MyReportsPage } from './pages/MyReportsPage'
export { default as ReportDetailPage } from './pages/ReportDetailPage'
export { default as AnimalsListPage } from './pages/AnimalsListPage'
export { default as AnimalFormPage } from './pages/AnimalFormPage'
export { default as HerdsListPage } from './pages/HerdsListPage'
export { default as HerdFormPage } from './pages/HerdFormPage'

// -- Veterinarian / para-vet -------------------------------------------------
export { default as VetDashboardPage } from './pages/VetDashboardPage'
export { default as VetCaseDetailPage } from './pages/VetCaseDetailPage'
export { default as ParaVetDashboardPage } from './pages/ParaVetDashboardPage'
export { default as ParaVetCaseDetailPage } from './pages/ParaVetCaseDetailPage'

// -- Shared across farmer / vet / para-vet -----------------------------------
export { default as HistoryPage } from './pages/HistoryPage'

// -- Official ----------------------------------------------------------------
export { default as OfficialDashboardPage } from './pages/OfficialDashboardPage'
export { default as OfficialAlertsPage } from './pages/OfficialAlertsPage'
export { default as OfficialAlertDetailPage } from './pages/OfficialAlertDetailPage'
export { default as OfficialEscalationsPage } from './pages/OfficialEscalationsPage'
export { default as OfficialEscalationDetailPage } from './pages/OfficialEscalationDetailPage'
export { default as OfficialTrendsPage } from './pages/OfficialTrendsPage'
export { default as OfficialGeospatialRiskPage } from './pages/OfficialGeospatialRiskPage'

// -- Admin -------------------------------------------------------------------
export { default as AdminApplicationsPage } from './pages/AdminApplicationsPage'

// -- Account / shared --------------------------------------------------------
export { default as SignupPage } from './pages/SignupPage'
export { default as FinishSetupPage } from './pages/FinishSetupPage'
export { default as AccountStatusPage } from './pages/AccountStatusPage'
export { default as MyProfilePage } from './pages/MyProfilePage'
export { default as NoAccessPage } from './pages/NoAccessPage'

/**
 * Empty during the bisect: there are no chunks left to warm, because every
 * page is in the main bundle. Layout still calls `preloadWhenIdle` with this,
 * which returns immediately for an empty list — so Layout needed no change
 * and the preloader is inert rather than removed.
 *
 * The type is unchanged so nothing downstream has to know this is a bisect.
 */
export const ROLE_ROUTE_CHUNKS: Record<string, Array<() => Promise<unknown>>> = {
  FARMER: [],
  VETERINARIAN: [],
  PARA_VET: [],
  OFFICIAL: [],
  ADMIN: [],
}
