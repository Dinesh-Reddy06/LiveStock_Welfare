import { Navigate, Route, Routes } from 'react-router-dom'

import Layout from './components/Layout'
import ProtectedRoute from './components/ProtectedRoute'
import RoleRoute from './components/RoleRoute'
import { AuthProvider, useAuth } from './context/AuthContext'
import AnimalFormPage from './pages/AnimalFormPage'
import AnimalsListPage from './pages/AnimalsListPage'
import FarmerDashboard from './pages/FarmerDashboard'
import FinishSetupPage from './pages/FinishSetupPage'
import HerdFormPage from './pages/HerdFormPage'
import HerdsListPage from './pages/HerdsListPage'
import LoginPage from './pages/LoginPage'
import MyProfilePage from './pages/MyProfilePage'
import MyReportsPage from './pages/MyReportsPage'
import NoAccessPage from './pages/NoAccessPage'
import OfficialAlertDetailPage from './pages/OfficialAlertDetailPage'
import OfficialAlertsPage from './pages/OfficialAlertsPage'
import OfficialDashboardPage from './pages/OfficialDashboardPage'
import OfficialTrendsPage from './pages/OfficialTrendsPage'
import ReportDetailPage from './pages/ReportDetailPage'
import ReportHealthIssue from './pages/ReportHealthIssue'
import ReportResult from './pages/ReportResult'
import SignupPage from './pages/SignupPage'
import VetCaseDetailPage from './pages/VetCaseDetailPage'
import VetDashboardPage from './pages/VetDashboardPage'
import { roleHomePath } from './utils/roleHome'

const _FARMER_LIKE = ['FARMER', 'FIELD_WORKER'] as const
const _VET = ['VETERINARIAN'] as const
const _OFFICIAL = ['OFFICIAL'] as const

// Role-aware landing spot for "/", used after login and for any unmatched
// path — a veterinarian has no use for the farmer dashboard, and vice
// versa. See utils/roleHome.ts.
function RoleHome() {
  const { profile } = useAuth()
  return <Navigate to={roleHomePath(profile?.role)} replace />
}

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignupPage />} />
        <Route path="/finish-setup" element={<FinishSetupPage />} />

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

            <Route element={<RoleRoute allow={[..._OFFICIAL]} />}>
              <Route path="/official/dashboard" element={<OfficialDashboardPage />} />
              <Route path="/official/alerts" element={<OfficialAlertsPage />} />
              <Route path="/official/alerts/:alertId" element={<OfficialAlertDetailPage />} />
              <Route path="/official/trends" element={<OfficialTrendsPage />} />
            </Route>

            <Route path="/no-access" element={<NoAccessPage />} />
            <Route path="/profile" element={<MyProfilePage />} />
          </Route>
        </Route>

        <Route path="/" element={<RoleHome />} />
        <Route path="*" element={<RoleHome />} />
      </Routes>
    </AuthProvider>
  )
}
