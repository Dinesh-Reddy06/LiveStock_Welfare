/**
 * Every cache key in one place.
 *
 * Keys are hierarchical arrays so a mutation can invalidate a whole family
 * with one call — `invalidateQueries({ queryKey: qk.animals.all })` covers
 * the list and every individual animal — instead of each page inventing its
 * own key and drifting out of sync with the invalidation that is supposed to
 * refresh it.
 */
export const qk = {
  profile: {
    me: ['profile', 'me'] as const,
    weather: ['profile', 'me', 'weather'] as const,
    documents: ['profile', 'me', 'documents'] as const,
  },

  animals: {
    all: ['animals'] as const,
    list: ['animals', 'list'] as const,
    detail: (animalId: string) => ['animals', 'detail', animalId] as const,
    history: (animalId: string) => ['animals', 'history', animalId] as const,
  },

  herds: {
    all: ['herds'] as const,
    list: ['herds', 'list'] as const,
    detail: (herdId: string) => ['herds', 'detail', herdId] as const,
    history: (herdId: string) => ['herds', 'history', herdId] as const,
  },

  reports: {
    all: ['reports'] as const,
    mine: ['reports', 'mine'] as const,
    detail: (reportId: string) => ['reports', 'detail', reportId] as const,
  },

  reference: {
    symptoms: ['reference', 'symptoms'] as const,
    // Reference data changes about never — see hooks.ts for its much longer
    // staleTime.
    adminAreas: ['reference', 'admin-areas'] as const,
    // Cached per district: the gazetteer is fetched from OpenStreetMap at
    // most once per district on the backend, and this keeps the client from
    // re-asking as a user moves between form steps.
    villages: (state: string, district: string) =>
      ['reference', 'villages', state, district] as const,
  },

  vet: {
    all: ['vet'] as const,
    cases: ['vet', 'cases'] as const,
  },

  paraVet: {
    all: ['para-vet'] as const,
    cases: ['para-vet', 'cases'] as const,
  },

  official: {
    all: ['official'] as const,
    dashboard: ['official', 'dashboard'] as const,
    alerts: (status?: string) => ['official', 'alerts', status ?? 'all'] as const,
    alertDetail: (alertId: string) => ['official', 'alerts', 'detail', alertId] as const,
    escalations: (status?: string) => ['official', 'escalations', status ?? 'all'] as const,
    escalationDetail: (escalationId: string) =>
      ['official', 'escalations', 'detail', escalationId] as const,
    trends: ['official', 'trends'] as const,
    environmentalTrends: ['official', 'trends', 'environment'] as const,
    geospatialRisk: ['official', 'geospatial-risk'] as const,
  },

  notifications: {
    all: ['notifications'] as const,
    list: ['notifications', 'list'] as const,
    unreadCount: ['notifications', 'unread-count'] as const,
  },

  admin: {
    all: ['admin'] as const,
    applications: (status?: string) => ['admin', 'applications', status ?? 'all'] as const,
  },

  facilities: {
    all: ['facilities'] as const,
    byDistrict: (district: string) => ['facilities', 'district', district] as const,
  },
} as const
