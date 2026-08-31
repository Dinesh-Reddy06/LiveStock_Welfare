export type Role = 'FARMER' | 'VETERINARIAN' | 'OFFICIAL' | 'PARA_VET'

// ---------------------------------------------------------------------------
// FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS (2026): a plain free-text
// address the caller types in for themselves or for the record they're
// creating — village/block/district/state, never a value selected from a
// dropdown of every other user's saved locations (see backend
// app/models/reference.py's AddressInput docstring). `block` is written as
// `string | null` to match how a saved LocationOption reads it back, but an
// empty/omitted block is sent as `undefined` on the way up.
export interface Address {
  village: string
  block?: string | null
  district: string
  state: string
}

export interface Profile {
  id: string
  full_name: string
  role: Role
  preferred_language: string
  // Internal id, kept only because a couple of endpoints (weather) still
  // key off it — never used to pick from a list of other users' locations.
  location_id: string | null
  // The caller's own editable address — always present once signup is
  // complete, prefilled on the profile form and fully editable there.
  address: LocationOption | null
  // Mandatory for every role as of this pass — still nullable in the
  // TypeScript type only to tolerate a profile row from before this change.
  phone_number: string | null
  created_at?: string
}

export interface ProfileUpdateInput {
  full_name: string
  preferred_language: string
  phone_number: string
  address: Address
}

export interface Symptom {
  id: string
  code: string
  category: string | null
  severity_weight: number
}

export interface LocationOption {
  id: string
  village: string
  block: string | null
  district: string
  state: string
}

export type AnimalType = 'CATTLE' | 'BUFFALO' | 'GOAT' | 'SHEEP' | 'POULTRY' | 'OTHER'

export interface Animal {
  id: string
  owner_id: string
  location_id: string
  animal_type: AnimalType
  name_or_tag: string | null
  date_of_birth: string | null
  approximate_age_years: number | null
  // The animal's own editable address (village/block/district/state) —
  // independent of the farmer's profile address and of any report's
  // incident address (Requirements Lock V2 section 3).
  address: LocationOption | null
  created_at?: string
}

export interface AnimalInput {
  animal_type: AnimalType
  address: Address
  name_or_tag: string | null
  date_of_birth: string | null
  approximate_age_years: number | null
}

export interface Herd {
  id: string
  owner_id: string
  location_id: string
  animal_type: AnimalType
  herd_name: string | null
  total_count: number
  address: LocationOption | null
  created_at?: string
}

export interface HerdInput {
  animal_type: AnimalType
  address: Address
  herd_name: string | null
  total_count: number
}

export type TriageLevel = 'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT'

export interface TriageResult {
  triage_level: TriageLevel
  risk_score: number
  reasons: string[]
  guidance: string
}

export interface HealthReportResponse {
  id: string
  animal_type: string
  affected_count: number
  death_count: number
  status: string
  triage: TriageResult
  created_at: string
}

// ---------------------------------------------------------------------------
// Vet Assistance & Case Management
// ---------------------------------------------------------------------------

// Reuses the health_reports.status values as the case-management state:
//   NEW           -> report filed, no assistance requested yet
//   UNDER_REVIEW  -> farmer requested veterinary assistance ("Pending")
//   INVESTIGATING -> a vet has claimed the case ("In progress")
//   RESOLVED      -> the claiming vet marked it resolved
export type ReportStatus = 'NEW' | 'UNDER_REVIEW' | 'INVESTIGATING' | 'RESOLVED'

export type MediaType = 'IMAGE' | 'VIDEO'

export interface MediaItem {
  id: string
  media_type: MediaType
  // Short-lived signed URL, freshly minted by the backend on every fetch —
  // don't cache/store this beyond the current page load.
  url: string
  uploaded_at: string
}

// A case_updates row's own status can also be 'FIELD_VISIT' (MAJOR PHASE 1,
// section A) — a para-vet's field note, which never changes the report's
// own `status` column (ReportStatus above). Kept as a separate type rather
// than widening ReportStatus itself, since health_reports.status can still
// never be FIELD_VISIT.
export type CaseUpdateStatus = ReportStatus | 'FIELD_VISIT'

export interface CaseUpdate {
  id: string
  status: CaseUpdateStatus
  notes: string | null
  updated_by_role: Role | null
  created_at: string
}

export interface ReporterContact {
  full_name: string
  // Only populated when the viewer is the report's own farmer, or the vet
  // who has claimed this specific case.
  phone_number: string | null
}

export interface HealthReportListItem {
  id: string
  animal_type: string
  affected_count: number
  death_count: number
  triage_level: TriageLevel
  status: ReportStatus
  assigned_vet_id: string | null
  created_at: string
}

export interface VetCaseListItem {
  id: string
  reporter_full_name: string
  animal_type: string
  affected_count: number
  death_count: number
  triage_level: TriageLevel
  risk_score: number
  status: ReportStatus
  assigned_to_me: boolean
  location: LocationOption
  created_at: string
}

export interface HealthReportDetail {
  id: string
  reporter: ReporterContact
  animal_type: string
  affected_count: number
  death_count: number
  location: LocationOption
  animal: Animal | null
  herd: Herd | null
  symptoms: string[]
  condition_trend: string | null
  description: string | null
  triage: TriageResult
  status: ReportStatus
  assigned_vet_id: string | null
  media: MediaItem[]
  case_updates: CaseUpdate[]
  // MAJOR PHASE 1: visible to the reporter, the assigned vet, and any
  // authorized para-vet — same "one connected system" transparency as
  // case_updates/media above. Always present (an empty array, never
  // undefined) even for a report with no referrals/escalations yet.
  diagnostic_referrals: DiagnosticReferral[]
  escalations: CaseEscalation[]
  created_at: string
  updated_at: string
}

export interface CaseStatusUpdateInput {
  status: 'INVESTIGATING' | 'RESOLVED'
  notes?: string | null
}

// ---------------------------------------------------------------------------
// Community Disease Surveillance & Early Warning / Official dashboard
// ---------------------------------------------------------------------------

// Matches alerts.alert_type's 3-value CHECK constraint exactly — see
// surveillance_engine.py's three detectors.
export type AlertType = 'SYMPTOM_CLUSTER' | 'HIGH_MORTALITY' | 'UNUSUAL_INCREASE'

// A deliberately different, coarser 3-value scale than TriageLevel above —
// a community-level pattern is a different kind of measurement than one
// report's individual urgency, so it isn't borrowed from that scale.
export type AlertRiskLevel = 'LOW' | 'MEDIUM' | 'HIGH'

export type AlertStatus = 'ACTIVE' | 'INVESTIGATING' | 'RESOLVED'

export interface AlertListItem {
  id: string
  alert_type: AlertType
  risk_level: AlertRiskLevel
  risk_score: number
  status: AlertStatus
  location: LocationOption | null
  description: string
  report_count: number
  window_start: string | null
  window_end: string | null
  created_at: string
  updated_at: string
}

// Deliberately carries no reporter identity/contact fields — community-level
// surveillance data only. See official_service.py's ContributingReportSummary.
export interface ContributingReportSummary {
  id: string
  animal_type: string
  affected_count: number
  death_count: number
  triage_level: TriageLevel | null
  condition_trend: string | null
  created_at: string
}

export interface AlertDetail {
  id: string
  alert_type: AlertType
  risk_level: AlertRiskLevel
  risk_score: number
  status: AlertStatus
  location: LocationOption | null
  description: string
  signals: string[]
  report_count: number
  window_start: string | null
  window_end: string | null
  contributing_reports: ContributingReportSummary[]
  created_at: string
  updated_at: string
}

export interface AlertStatusUpdateInput {
  status: AlertStatus
}

export interface DashboardSummary {
  total_reports: number
  recent_reports_7d: number
  active_cases: number
  high_urgent_reports: number
  active_alerts: number
  recent_alerts: AlertListItem[]
}

export interface DailyCount {
  date: string
  count: number
}

export interface SeverityCount {
  level: string
  count: number
}

export interface SymptomCount {
  code: string
  count: number
}

export interface AnimalTypeCount {
  animal_type: string
  count: number
}

export interface LocationCount {
  location: LocationOption
  report_count: number
  high_urgent_count: number
}

export interface TrendsData {
  window_days: number
  reports_over_time: DailyCount[]
  severity_distribution: SeverityCount[]
  top_symptoms: SymptomCount[]
  animal_type_distribution: AnimalTypeCount[]
  location_distribution: LocationCount[]
}

// ---------------------------------------------------------------------------
// Phase 6: Smart Geographic Routing & Jurisdiction Management
// ---------------------------------------------------------------------------

// Shared shape for both a veterinarian's service areas (GET/PUT
// /vet/service-areas) and an official's jurisdiction (GET/PUT
// /official/jurisdictions) — district-based only, see geo_service.py.
// An empty list means "unscoped": see the sees-everything fallback
// documented on the backend for accounts that haven't configured this yet.
export interface DistrictAssignment {
  districts: string[]
}

// ---------------------------------------------------------------------------
// Phase 7: Weather & Environmental Intelligence
// ---------------------------------------------------------------------------

// One real reading for a location -- `observed_at` may be older than "now"
// (a stale-cache fallback), so it's always shown alongside the numbers
// rather than implying this is necessarily live. All fields except
// `observed_at` are optional because a real provider can legitimately
// return a partial reading.
export interface WeatherSnapshot {
  location_id: string
  temperature_c: number | null
  humidity_percent: number | null
  rainfall_mm: number | null
  weather_condition: string | null
  observed_at: string
}

// General livestock-care awareness, never a diagnosis -- see
// weather_service.py's advisory thresholds.
export interface EnvironmentalAdvisory {
  code: string
  title: string
  message: string
}

// Returned by both GET /health-reports/{id}/weather and
// GET /official/alerts/{id}/weather. `weather` is null (with a plain
// `unavailable_reason`) when no reading could be resolved -- never fake
// numbers to fill the gap.
export interface WeatherContext {
  location_id: string
  weather: WeatherSnapshot | null
  advisories: EnvironmentalAdvisory[]
  unavailable_reason: string | null
}

// ---------------------------------------------------------------------------
// MAJOR PHASE 1: Health Records, Para-Vet Support & Diagnostics/Escalation
// ---------------------------------------------------------------------------

// -- C/D: vaccination & treatment records (vaccination_records /
// treatment_records — both already existed in the schema; see care.py) ----

export interface VaccinationRecord {
  id: string
  animal_id: string | null
  herd_id: string | null
  vaccine_name: string
  vaccination_date: string
  next_due_date: string | null
  administered_by: string | null
  administered_by_name: string | null
  notes: string | null
  created_at?: string
}

// Exactly one of animal_id/herd_id must be set — enforced both here (the
// caller always supplies one or the other, never both/neither) and again on
// the backend (VaccinationCreate's own validator).
export interface VaccinationInput {
  animal_id?: string | null
  herd_id?: string | null
  vaccine_name: string
  vaccination_date: string
  next_due_date?: string | null
  notes?: string | null
}

export interface TreatmentRecord {
  id: string
  animal_id: string | null
  herd_id: string | null
  related_report_id: string | null
  treatment_date: string
  treatment_description: string
  provided_by: string | null
  provided_by_name: string | null
  notes: string | null
  created_at?: string
}

export interface TreatmentInput {
  animal_id?: string | null
  herd_id?: string | null
  related_report_id?: string | null
  treatment_date: string
  treatment_description: string
  notes?: string | null
}

// -- B: unified animal/herd health-history timeline -----------------------

export type HistoryEventType = 'HEALTH_REPORT' | 'VACCINATION' | 'TREATMENT' | 'DIAGNOSTIC_REFERRAL'

export interface HistoryEvent {
  id: string
  event_type: HistoryEventType
  occurred_at: string
  title: string
  description: string | null
  status: string | null
  recorded_by_name: string | null
  related_report_id: string | null
}

export interface AnimalHistory {
  animal: Animal
  events: HistoryEvent[]
}

export interface HerdHistory {
  herd: Herd
  events: HistoryEvent[]
}

// -- E: diagnostic/veterinary facilities (reference data only — never
// hardcoded on the frontend, always fetched from GET /facilities) --------

export type FacilityType = 'LABORATORY' | 'DISPENSARY' | 'HOSPITAL' | 'CLINIC'

export interface Facility {
  id: string
  name: string
  facility_type: FacilityType
  location: LocationOption
  phone_number: string | null
  notes: string | null
  created_at?: string | null
}

// req #10: self-service registration of a new diagnostic center/lab (or
// dispensary/hospital/clinic) — POST /facilities.
export interface FacilityInput {
  name: string
  facility_type: FacilityType
  address: Address
  phone_number?: string | null
  notes?: string | null
}

// -- F: sample collection + diagnostic referral ----------------------------

export type ReferralStatus = 'REQUESTED' | 'SAMPLE_COLLECTED' | 'SENT' | 'RESULT_AVAILABLE'

export interface DiagnosticReferral {
  id: string
  report_id: string
  facility: Facility
  requested_by: string
  requested_by_name: string | null
  status: ReferralStatus
  sample_type: string | null
  notes: string | null
  result_notes: string | null
  requested_at: string
  sample_collected_at: string | null
  sent_at: string | null
  result_at: string | null
  updated_at: string
}

export interface DiagnosticReferralInput {
  facility_id: string
  sample_type?: string | null
  notes?: string | null
}

// Only the three forward steps a vet can move a referral through after
// creation — it always starts life as REQUESTED.
export interface DiagnosticReferralStatusInput {
  status: 'SAMPLE_COLLECTED' | 'SENT' | 'RESULT_AVAILABLE'
  result_notes?: string | null
}

// -- G: case escalation -----------------------------------------------------

export type EscalationStatus = 'OPEN' | 'ACKNOWLEDGED' | 'RESOLVED'

export interface CaseEscalation {
  id: string
  report_id: string
  escalated_by: string
  escalated_by_name: string | null
  district: string
  reason: string
  status: EscalationStatus
  resolution_notes: string | null
  created_at: string
  updated_at: string
}

// Official's escalation queue row — carries just enough non-identifying
// report context (severity, animal type, location) to triage, the same
// PII-free pattern as ContributingReportSummary/AlertListItem above.
export interface CaseEscalationListItem extends CaseEscalation {
  location: LocationOption | null
  triage_level: TriageLevel | null
  animal_type: string | null
}

export interface CaseEscalationDetail {
  escalation: CaseEscalation
  report: ContributingReportSummary | null
  location: LocationOption | null
}

export interface CaseEscalationInput {
  reason: string
}

export interface CaseEscalationStatusInput {
  status: 'ACKNOWLEDGED' | 'RESOLVED'
  resolution_notes?: string | null
}

// -- A: para-veterinary worker field-visit note ----------------------------

// req #12/#13: structured Yes/No intervention fields alongside the free-text
// note — never a diagnosis, only "what was done". When set, the backend
// also writes a real vaccination/treatment record so it shows up in the
// animal/herd's health history (see FieldVisitForm.tsx / history_service.py).
export interface FieldVisitNoteInput {
  notes: string
  vaccination_given: boolean
  vaccine_name?: string | null
  vaccination_date?: string | null
  vaccination_notes?: string | null
  first_aid_given: boolean
  first_aid_details?: string | null
  first_aid_date?: string | null
}

// ---------------------------------------------------------------------------
// Req #14: in-app notifications
// ---------------------------------------------------------------------------

export type NotificationType = 'CASE_UPDATE' | 'ALERT' | 'TRIAGE_RESULT' | 'VACCINATION_REMINDER' | 'GENERAL'

export interface NotificationItem {
  id: string
  type: NotificationType
  title: string
  message: string
  is_read: boolean
  // When set, the frontend can link straight through to the underlying
  // case (role-aware — see notificationMeta.ts) or alert. Never both at
  // once in practice, but the type allows either or neither.
  related_report_id: string | null
  related_alert_id: string | null
  created_at: string
}

export interface UnreadCount {
  unread_count: number
}

// ---------------------------------------------------------------------------
// req #17: Geospatial Risk Mapping — a village -> block -> district ranking
// of real report/alert activity. `has_coordinates` is always false in this
// deployment (no reliably-populated lat/lon on `locations`) — this is
// intentionally a ranked hierarchy, never a map with invented coordinates.
// ---------------------------------------------------------------------------

export interface VillageRisk {
  village: string
  district: string
  block: string | null
  report_count: number
  high_urgent_count: number
  active_alert_count: number
  risk_score: number
}

export interface BlockRisk {
  block: string | null
  report_count: number
  high_urgent_count: number
  active_alert_count: number
  risk_score: number
  villages: VillageRisk[]
}

export interface DistrictRisk {
  district: string
  rank: number
  report_count: number
  high_urgent_count: number
  active_alert_count: number
  risk_score: number
  blocks: BlockRisk[]
}

export interface GeospatialRiskData {
  window_days: number
  has_coordinates: boolean
  districts: DistrictRisk[]
}
