import { Navigate, Outlet } from 'react-router-dom'

import { useAuth } from '../context/AuthContext'
import AppBootSplash from './AppBootSplash'

export default function ProtectedRoute() {
  const { session, loading, profile, profileLoading } = useAuth()

  // PERFORMANCE: this gate is why the tab-switch reload was so visible —
  // returning `<AppBootSplash/>` unmounts the entire application, and
  // `profileLoading` used to flip back to true on every auth event,
  // including a tab refocus. AuthContext now only sets it while we
  // genuinely do not yet know whether a profile exists, so in practice
  // this branch is reached once per cold start and never again.
  if (loading) return <AppBootSplash />
  if (!session) return <Navigate to="/login" replace />
  // PHASE 1 BUG FIX (item 2, "auth/profile races"): `profile` is fetched
  // asynchronously after `session` resolves (see AuthContext.loadProfile).
  // Without waiting on `profileLoading` too, this used to treat "profile
  // hasn't loaded yet" the same as "confirmed no profile exists" and bounce
  // a perfectly normal login/refresh over to /finish-setup before the fetch
  // even completed. Wait for the fetch to actually finish before deciding.
  if (profileLoading) return <AppBootSplash />
  // Authenticated but no profile row yet (e.g. signup was interrupted) —
  // send to the retry screen instead of a broken/half-empty dashboard.
  if (!profile) return <Navigate to="/finish-setup" replace />
  // PHASE 2 (2026), item 5: a PENDING or REJECTED professional has no
  // dashboard behind this route at all — every route this component guards
  // is either a role dashboard or the shared profile/no-access pages, none
  // of which item 5 wants a PENDING/REJECTED account to reach. This is the
  // FRONTEND half of the gate; app/auth/dependencies.py's require_role
  // enforces the same rule at the API layer regardless of what this route
  // guard does (item 5: "Do not rely only on hidden frontend navigation").
  if (profile.verification_status === 'PENDING' || profile.verification_status === 'REJECTED') {
    return <Navigate to="/account-status" replace />
  }

  return <Outlet />
}
