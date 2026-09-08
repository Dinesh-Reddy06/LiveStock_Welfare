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
// `null` as well as `undefined`: AuthContext models "no profile row" as
// `null` (see its `profile: Profile | null`), while a caller reading an
// optional field hands over `undefined`. This function's body already
// answers both the same way, so the signature says so rather than making
// every caller launder one into the other — the `!profile` guard below is
// the real contract, and this is what it has always meant.
export function postAuthPath(
  profile: Pick<Profile, 'role' | 'verification_status'> | null | undefined,
): string {
  if (!profile) return '/no-access'
  if (profile.verification_status === 'PENDING' || profile.verification_status === 'REJECTED') {
    return '/account-status'
  }
  return roleHomePath(profile.role)
}
