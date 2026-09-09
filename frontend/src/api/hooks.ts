import { useMutation, useQuery, useQueryClient, type UseQueryOptions } from '@tanstack/react-query'

import type {
  AdminArea,
  AlertDetail,
  AlertListItem,
  Animal,
  AnimalHistory,
  ApplicationSummary,
  CaseEscalationDetail,
  CaseEscalationListItem,
  DashboardSummary,
  EnvironmentalTrends,
  Facility,
  GeospatialRiskData,
  HealthReportDetail,
  HealthReportListItem,
  HealthReportResponse,
  Herd,
  HerdHistory,
  NotificationItem,
  Symptom,
  TrendsData,
  UnreadCount,
  Village,
  VetCaseListItem,
  WeatherContext,
} from '../types'
import { apiClient } from './apiClient'
import { qk } from './queryKeys'

/**
 * Every server resource this app reads or writes, as a typed hook.
 *
 * Pages no longer own their own `useEffect` + `useState` fetch: they call a
 * hook here and get cached, deduplicated data. Two components asking for
 * `/animals` in the same tick issue one request; navigating away and back
 * inside the stale window issues none.
 *
 * Mutations update or invalidate exactly the keys they affect, so a write
 * refreshes the affected list rather than the whole application.
 */

// Reference data (symptoms, states, districts) is effectively static for a
// session — no reason to ever re-request it.
const REFERENCE_STALE_TIME_MS = 24 * 60 * 60_000

// Anything a person is actively working through (a case list, an alert
// queue) benefits from a shorter window than the 5-minute default.
const WORKING_SET_STALE_TIME_MS = 60_000

type QueryTuning<T> = Partial<Pick<UseQueryOptions<T>, 'enabled' | 'staleTime' | 'refetchInterval'>>

// ---------------------------------------------------------------------------
// Farmer: animals, herds, reports
// ---------------------------------------------------------------------------

export function useAnimals(options: QueryTuning<Animal[]> = {}) {
  return useQuery({
    queryKey: qk.animals.list,
    queryFn: () => apiClient.get<Animal[]>('/animals'),
    ...options,
  })
}

export function useAnimal(animalId: string | undefined) {
  return useQuery({
    queryKey: qk.animals.detail(animalId ?? ''),
    queryFn: () => apiClient.get<Animal>(`/animals/${animalId}`),
    enabled: Boolean(animalId),
  })
}

export function useAnimalHistory(animalId: string | undefined) {
  return useQuery({
    queryKey: qk.animals.history(animalId ?? ''),
    queryFn: () => apiClient.get<AnimalHistory>(`/animals/${animalId}/history`),
    enabled: Boolean(animalId),
  })
}

export function useHerds(options: QueryTuning<Herd[]> = {}) {
  return useQuery({
    queryKey: qk.herds.list,
    queryFn: () => apiClient.get<Herd[]>('/herds'),
    ...options,
  })
}

export function useHerd(herdId: string | undefined) {
  return useQuery({
    queryKey: qk.herds.detail(herdId ?? ''),
    queryFn: () => apiClient.get<Herd>(`/herds/${herdId}`),
    enabled: Boolean(herdId),
  })
}

export function useHerdHistory(herdId: string | undefined) {
  return useQuery({
    queryKey: qk.herds.history(herdId ?? ''),
    queryFn: () => apiClient.get<HerdHistory>(`/herds/${herdId}/history`),
    enabled: Boolean(herdId),
  })
}

/**
 * Create or update an animal.
 *
 * Invalidates the animal family rather than reloading the page: the list
 * refreshes, the farmer dashboard's count follows from the same cache entry,
 * and nothing else on screen is disturbed.
 */
export function useSaveAnimal() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ animalId, payload }: { animalId?: string; payload: unknown }) =>
      animalId
        ? apiClient.put<Animal>(`/animals/${animalId}`, payload)
        : apiClient.post<Animal>('/animals', payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.animals.all })
    },
  })
}

export function useDeleteAnimal() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (animalId: string) => apiClient.delete(`/animals/${animalId}`),
    onSuccess: (_result, animalId) => {
      // Drop the row from the cached list immediately, then let the
      // background invalidation confirm it — the row disappears at click
      // speed instead of after a round trip plus a refetch.
      queryClient.setQueryData<Animal[]>(qk.animals.list, (list) =>
        list?.filter((a) => a.id !== animalId),
      )
      queryClient.removeQueries({ queryKey: qk.animals.detail(animalId) })
      void queryClient.invalidateQueries({ queryKey: qk.animals.all })
    },
  })
}

export function useSaveHerd() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ herdId, payload }: { herdId?: string; payload: unknown }) =>
      herdId ? apiClient.put<Herd>(`/herds/${herdId}`, payload) : apiClient.post<Herd>('/herds', payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.herds.all })
    },
  })
}

export function useDeleteHerd() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (herdId: string) => apiClient.delete(`/herds/${herdId}`),
    onSuccess: (_result, herdId) => {
      queryClient.setQueryData<Herd[]>(qk.herds.list, (list) => list?.filter((h) => h.id !== herdId))
      queryClient.removeQueries({ queryKey: qk.herds.detail(herdId) })
      void queryClient.invalidateQueries({ queryKey: qk.herds.all })
    },
  })
}

export function useMyReports(options: QueryTuning<HealthReportListItem[]> = {}) {
  return useQuery({
    queryKey: qk.reports.mine,
    queryFn: () => apiClient.get<HealthReportListItem[]>('/health-reports/me'),
    ...options,
  })
}

export function useReportDetail(reportId: string | undefined) {
  return useQuery({
    queryKey: qk.reports.detail(reportId ?? ''),
    queryFn: () => apiClient.get<HealthReportDetail>(`/health-reports/${reportId}`),
    enabled: Boolean(reportId),
  })
}

/**
 * Ask for veterinary assistance on an existing report. Writes the updated
 * report into its own cache entry and refreshes the farmer's report list,
 * so the page shows the new status without re-fetching either.
 */
export function useRequestAssistance() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (reportId: string) =>
      apiClient.post<HealthReportDetail>(`/health-reports/${reportId}/request-assistance`, {}),
    onSuccess: (updated, reportId) => {
      queryClient.setQueryData(qk.reports.detail(reportId), updated)
      void queryClient.invalidateQueries({ queryKey: qk.reports.mine })
    },
  })
}

/** Submit a new health report. Invalidates the farmer's list and dashboard
 *  counts; the triage result itself comes back in the response. */
export function useSubmitReport() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: unknown) => apiClient.post<HealthReportResponse>('/health-reports', payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.reports.all })
    },
  })
}

export function useDeleteReportMedia() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ reportId, mediaId }: { reportId: string; mediaId: string }) =>
      apiClient.delete(`/health-reports/${reportId}/media/${mediaId}`),
    onSuccess: (_result, { reportId }) => {
      void queryClient.invalidateQueries({ queryKey: qk.reports.detail(reportId) })
    },
  })
}

/** Vaccination and treatment records both refresh the same history view. */
export function useAddHealthRecord(kind: 'vaccinations' | 'treatments') {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: unknown) => apiClient.post(`/${kind}`, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.animals.all })
      void queryClient.invalidateQueries({ queryKey: qk.herds.all })
    },
  })
}

/**
 * India's States/UTs and their districts — the vocabulary the address
 * dropdowns are built from.
 *
 * One request for the entire country (~13 KB), cached for a day. Choosing a
 * state filters its districts from THIS payload rather than issuing a
 * per-state request, so changing the state dropdown costs nothing on the
 * network. That matters on the connections this app targets: a lookup per
 * keystroke or per selection would be the slowest part of signing up.
 */
export function useAdminAreas() {
  return useQuery({
    queryKey: qk.reference.adminAreas,
    queryFn: () => apiClient.get<AdminArea[]>('/reference/admin-areas'),
    staleTime: REFERENCE_STALE_TIME_MS,
    gcTime: REFERENCE_STALE_TIME_MS,
  })
}


/**
 * Villages in one district, for the State -> District -> Village dropdown.
 *
 * Only fires once both a state and a district are chosen — a village list is
 * meaningless without them, and the endpoint requires both. Reference data
 * about places, so it is cached as long as the admin areas are; it does not
 * change while someone fills in a form.
 */
export function useVillages(state: string | undefined, district: string | undefined) {
  const enabled = Boolean(state && district)
  return useQuery({
    queryKey: qk.reference.villages(state ?? '', district ?? ''),
    queryFn: () =>
      apiClient.get<Village[]>(
        `/reference/villages?state=${encodeURIComponent(state ?? '')}&district=${encodeURIComponent(district ?? '')}`,
      ),
    enabled,
    staleTime: REFERENCE_STALE_TIME_MS,
    // A district with no mapped settlements is a real answer, not a failure
    // to retry at.
    retry: false,
  })
}

export function useSymptoms() {
  return useQuery({
    queryKey: qk.reference.symptoms,
    queryFn: () => apiClient.get<Symptom[]>('/reference/symptoms'),
    staleTime: REFERENCE_STALE_TIME_MS,
  })
}

// ---------------------------------------------------------------------------
// Farmer dashboard weather — deliberately isolated
// ---------------------------------------------------------------------------

/**
 * Weather for the caller's saved location.
 *
 * Its own query, so a slow or failing Open-Meteo lookup degrades the weather
 * card alone and never the dashboard around it. `retry: false` because the
 * backend already retries/falls back internally and returns an explicit
 * "unavailable" payload rather than an error — a client-side retry storm on
 * a weak link would only make the page slower.
 */
export function useMyWeather(enabled = true) {
  return useQuery({
    queryKey: qk.profile.weather,
    queryFn: () => apiClient.get<WeatherContext>('/profiles/me/weather'),
    enabled,
    staleTime: 30 * 60_000,
    retry: false,
  })
}

/**
 * Environmental TRENDS for the official's jurisdiction — the only other
 * weather surface in the app, and a different question entirely from
 * useMyWeather above (see types/index.ts for the split).
 *
 * Longer staleTime than the farmer's current conditions, because this is a
 * 30-day aggregate: it genuinely does not change minute to minute, and an
 * official flipping between Trends and Alerts should never re-request it.
 * Unlike the per-location weather endpoints this one makes no external
 * provider call at all — it reads stored observations — so it is allowed to
 * retry normally.
 */
export function useOfficialEnvironmentalTrends() {
  return useQuery({
    queryKey: qk.official.environmentalTrends,
    queryFn: () => apiClient.get<EnvironmentalTrends>('/official/trends/environment'),
    staleTime: 30 * 60_000,
  })
}

// ---------------------------------------------------------------------------
// Vet / para-vet
// ---------------------------------------------------------------------------

export function useVetCases() {
  return useQuery({
    queryKey: qk.vet.cases,
    queryFn: () => apiClient.get<VetCaseListItem[]>('/vet/cases'),
    staleTime: WORKING_SET_STALE_TIME_MS,
  })
}

export function useParaVetCases() {
  return useQuery({
    queryKey: qk.paraVet.cases,
    queryFn: () => apiClient.get<VetCaseListItem[]>('/para-vet/cases'),
    staleTime: WORKING_SET_STALE_TIME_MS,
  })
}

/**
 * Claim a case. Writes the updated report straight into its detail cache and
 * invalidates the case list — no full-page refetch, which is what made
 * "accept case" feel slow.
 */
export function useClaimCase() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (reportId: string) =>
      apiClient.post<HealthReportDetail>(`/vet/cases/${reportId}/claim`, {}),
    onSuccess: (updated, reportId) => {
      queryClient.setQueryData(qk.reports.detail(reportId), updated)
      void queryClient.invalidateQueries({ queryKey: qk.vet.cases })
    },
  })
}

/** Record a para-vet field visit against a case. */
export function useAddFieldVisit() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ reportId, payload }: { reportId: string; payload: unknown }) =>
      apiClient.post<HealthReportDetail>(`/para-vet/cases/${reportId}/field-visit`, payload),
    onSuccess: (updated, { reportId }) => {
      queryClient.setQueryData(qk.reports.detail(reportId), updated)
      void queryClient.invalidateQueries({ queryKey: qk.paraVet.cases })
    },
  })
}

export function useUpdateCaseStatus() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ reportId, status, notes }: { reportId: string; status: string; notes?: string }) =>
      apiClient.put<HealthReportDetail>(`/vet/cases/${reportId}/status`, { status, notes }),
    onSuccess: (updated, { reportId }) => {
      queryClient.setQueryData(qk.reports.detail(reportId), updated)
      void queryClient.invalidateQueries({ queryKey: qk.vet.cases })
      void queryClient.invalidateQueries({ queryKey: qk.paraVet.cases })
    },
  })
}

// ---------------------------------------------------------------------------
// Official surveillance
// ---------------------------------------------------------------------------

export function useOfficialDashboard() {
  return useQuery({
    queryKey: qk.official.dashboard,
    queryFn: () => apiClient.get<DashboardSummary>('/official/dashboard'),
    staleTime: WORKING_SET_STALE_TIME_MS,
  })
}

export function useOfficialAlerts(status?: string) {
  const query = status ? `?status=${encodeURIComponent(status)}` : ''
  return useQuery({
    queryKey: qk.official.alerts(status),
    queryFn: () => apiClient.get<AlertListItem[]>(`/official/alerts${query}`),
    staleTime: WORKING_SET_STALE_TIME_MS,
  })
}

export function useOfficialAlertDetail(alertId: string | undefined) {
  return useQuery({
    queryKey: qk.official.alertDetail(alertId ?? ''),
    queryFn: () => apiClient.get<AlertDetail>(`/official/alerts/${alertId}`),
    enabled: Boolean(alertId),
  })
}

export function useOfficialEscalations(status?: string) {
  const query = status ? `?status=${encodeURIComponent(status)}` : ''
  return useQuery({
    queryKey: qk.official.escalations(status),
    queryFn: () => apiClient.get<CaseEscalationListItem[]>(`/official/escalations${query}`),
    staleTime: WORKING_SET_STALE_TIME_MS,
  })
}

export function useOfficialEscalationDetail(escalationId: string | undefined) {
  return useQuery({
    queryKey: qk.official.escalationDetail(escalationId ?? ''),
    queryFn: () => apiClient.get<CaseEscalationDetail>(`/official/escalations/${escalationId}`),
    enabled: Boolean(escalationId),
  })
}

export function useUpdateEscalationStatus() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      escalationId,
      status,
      resolutionNotes,
    }: {
      escalationId: string
      status: string
      resolutionNotes?: string | null
    }) =>
      apiClient.put<CaseEscalationDetail>(`/official/escalations/${escalationId}/status`, {
        status,
        resolution_notes: resolutionNotes ?? null,
      }),
    onSuccess: (updated, { escalationId }) => {
      queryClient.setQueryData(qk.official.escalationDetail(escalationId), updated)
      // Both the escalation queue and the dashboard's open-escalation count
      // read from these keys.
      void queryClient.invalidateQueries({ queryKey: ['official', 'escalations'] })
      void queryClient.invalidateQueries({ queryKey: qk.official.dashboard })
    },
  })
}

export function useOfficialTrends() {
  return useQuery({
    queryKey: qk.official.trends,
    queryFn: () => apiClient.get<TrendsData>('/official/trends'),
  })
}

export function useGeospatialRisk() {
  return useQuery({
    queryKey: qk.official.geospatialRisk,
    queryFn: () => apiClient.get<GeospatialRiskData>('/official/geospatial-risk'),
  })
}

/** Manual alert recompute — invalidates every official view it can change. */
export function useRecomputeAlerts() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiClient.post<AlertListItem[]>('/official/alerts/recompute', {}),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.official.all })
    },
  })
}

export function useUpdateAlertStatus() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ alertId, status }: { alertId: string; status: string }) =>
      apiClient.put<AlertDetail>(`/official/alerts/${alertId}/status`, { status }),
    onSuccess: (updated, { alertId }) => {
      queryClient.setQueryData(qk.official.alertDetail(alertId), updated)
      void queryClient.invalidateQueries({ queryKey: qk.official.dashboard })
      void queryClient.invalidateQueries({ queryKey: ['official', 'alerts'] })
    },
  })
}

// ---------------------------------------------------------------------------
// Notifications
// ---------------------------------------------------------------------------

/**
 * Unread badge count.
 *
 * `refetchInterval` replaces NotificationBell's hand-rolled `setInterval`,
 * which was keyed on the `profile` object and so tore itself down and fired
 * an extra request every time the profile reference changed. React Query
 * pauses this poll while the tab is hidden, so a backgrounded tab stops
 * spending the user's data entirely.
 */
export function useUnreadCount(enabled: boolean, intervalMs = 60_000) {
  return useQuery({
    queryKey: qk.notifications.unreadCount,
    queryFn: () => apiClient.get<UnreadCount>('/notifications/me/unread-count'),
    enabled,
    refetchInterval: intervalMs,
    refetchIntervalInBackground: false,
    staleTime: 30_000,
  })
}

/** The dropdown's list — only fetched once the panel is actually opened. */
export function useNotifications(enabled: boolean) {
  return useQuery({
    queryKey: qk.notifications.list,
    queryFn: () => apiClient.get<NotificationItem[]>('/notifications/me'),
    enabled,
    staleTime: 30_000,
  })
}

export function useMarkNotificationRead() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (notificationId: string) =>
      apiClient.put(`/notifications/${notificationId}/read`, {}),
    // Optimistic: the badge and row update instantly, which matters most on
    // exactly the connections where the round trip is slowest.
    onMutate: async (notificationId: string) => {
      await queryClient.cancelQueries({ queryKey: qk.notifications.all })
      const previousList = queryClient.getQueryData<NotificationItem[]>(qk.notifications.list)
      const previousCount = queryClient.getQueryData<UnreadCount>(qk.notifications.unreadCount)

      queryClient.setQueryData<NotificationItem[]>(qk.notifications.list, (list) =>
        list?.map((n) => (n.id === notificationId ? { ...n, is_read: true } : n)),
      )
      queryClient.setQueryData<UnreadCount>(qk.notifications.unreadCount, (current) =>
        current ? { unread_count: Math.max(0, current.unread_count - 1) } : current,
      )
      return { previousList, previousCount }
    },
    onError: (_error, _id, context) => {
      // Put back exactly what was there before the optimistic edit.
      if (context?.previousList) {
        queryClient.setQueryData(qk.notifications.list, context.previousList)
      }
      if (context?.previousCount) {
        queryClient.setQueryData(qk.notifications.unreadCount, context.previousCount)
      }
    },
  })
}

export function useMarkAllNotificationsRead() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiClient.put<UnreadCount>('/notifications/read-all', {}),
    onSuccess: () => {
      queryClient.setQueryData<UnreadCount>(qk.notifications.unreadCount, { unread_count: 0 })
      queryClient.setQueryData<NotificationItem[]>(qk.notifications.list, (list) =>
        list?.map((n) => ({ ...n, is_read: true })),
      )
    },
  })
}

// ---------------------------------------------------------------------------
// Admin
// ---------------------------------------------------------------------------

export function useAdminApplications(status?: string) {
  const query = status ? `?status=${encodeURIComponent(status)}` : ''
  return useQuery({
    queryKey: qk.admin.applications(status),
    queryFn: () => apiClient.get<ApplicationSummary[]>(`/admin/applications${query}`),
    staleTime: WORKING_SET_STALE_TIME_MS,
  })
}

export function useReviewApplication() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      profileId,
      decision,
      reason,
    }: {
      profileId: string
      decision: 'approve' | 'reject'
      reason?: string | null
    }) =>
      decision === 'approve'
        ? apiClient.post(`/admin/applications/${profileId}/approve`, {})
        : apiClient.post(`/admin/applications/${profileId}/reject`, { reason: reason || null }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.admin.all })
    },
  })
}

// ---------------------------------------------------------------------------
// Facilities (used by the vet diagnostics/escalation card)
// ---------------------------------------------------------------------------

export function useFacilities(district: string | undefined) {
  return useQuery({
    queryKey: qk.facilities.byDistrict(district ?? ''),
    queryFn: () => apiClient.get<Facility[]>(`/facilities?district=${encodeURIComponent(district ?? '')}`),
    enabled: Boolean(district),
    staleTime: REFERENCE_STALE_TIME_MS,
  })
}
