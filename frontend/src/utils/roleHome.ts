import type { Profile, Role } from '../types'

// The single source of truth for "where does this role land by default" —
// used by both the root-path redirect and the role-gated route guards, so
// a role that matches none of the guarded sections can never end up
// bouncing between them in a redirect loop.
export function roleHomePath(role: Role | undefined): string {
  if (role === 'VETERINARIAN') return '/vet/cases'
  if (role === 'PARA_VET') return '/para-vet/cases'
  if (role === 'FARMER') return '/dashboard'
  if (role === 'OFFICIAL') return '/official/dashboard'
  if (role === 'ADMIN') return '/admin/applications'
  return '/no-access'
}

// PHASE 2 (2026), item 5: where a just-authenticated profile lands —
// PENDING/REJECTED never go to their role's dashboard (there isn't one to
// show them yet), regardless of what role they registered as; only
// APPROVED/ACTIVE proceed to roleHomePath above. Used anywhere a profile
// was just created/loaded and needs a first destination (SignupPage,
// FinishSetupPage, RoleHome) — ProtectedRoute enforces the same rule for
// every OTHER navigation, so this only needs to get the FIRST redirect
// right.
export function postAuthPath(profile: Pick<Profile, 'role' | 'verification_status'> | undefined): string {
  if (!profile) return '/no-access'
  if (profile.verification_status === 'PENDING' || profile.verification_status === 'REJECTED') {
    return '/account-status'
  }
  return roleHomePath(profile.role)
}
