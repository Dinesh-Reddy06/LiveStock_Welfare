import type { Role } from '../types'

// The single source of truth for "where does this role land by default" —
// used by both the root-path redirect and the role-gated route guards, so
// a role that matches none of the guarded sections can never end up
// bouncing between them in a redirect loop.
export function roleHomePath(role: Role | undefined): string {
  if (role === 'VETERINARIAN') return '/vet/cases'
  if (role === 'PARA_VET') return '/para-vet/cases'
  if (role === 'FARMER') return '/dashboard'
  if (role === 'OFFICIAL') return '/official/dashboard'
  return '/no-access'
}
