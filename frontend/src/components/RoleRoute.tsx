import { Navigate, Outlet } from 'react-router-dom'

import { useAuth } from '../context/AuthContext'
import type { Role } from '../types'
import { roleHomePath } from '../utils/roleHome'

interface RoleRouteProps {
  allow: Role[]
}

/**
 * Frontend-only convenience redirect — NOT the security boundary. Every
 * backend endpoint enforces its own role/ownership checks independently
 * (see require_role/_can_view in the backend), so this component exists
 * purely so a farmer doesn't land on a vet-only page (or vice versa) and
 * see a confusing 403 — it just routes them to where they belong.
 *
 * The redirect target always comes from roleHomePath(), the same helper
 * used for the root-path redirect — never a hardcoded "the other section's
 * URL" — so a role that belongs to neither guarded section (e.g. OFFICIAL,
 * out of scope this phase) lands on /no-access instead of bouncing between
 * two route guards that both reject it.
 */
export default function RoleRoute({ allow }: RoleRouteProps) {
  const { profile } = useAuth()
  if (!profile) return null // ProtectedRoute above already handles the no-profile case
  if (!allow.includes(profile.role)) return <Navigate to={roleHomePath(profile.role)} replace />
  return <Outlet />
}
