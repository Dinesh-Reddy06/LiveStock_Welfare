export type Role = 'FARMER' | 'VETERINARIAN' | 'OFFICIAL' | 'PARA_VET' | 'ADMIN'

// PHASE 2 (2026), items 4/5: FARMER and ADMIN are always "ACTIVE" (no
// verification step, immediate access). VETERINARIAN/PARA_VET/OFFICIAL
// start "PENDING" at signup and only an ADMIN can move them to "APPROVED"
// or "REJECTED" — never self-service, never client-settable.
export type VerificationStatus = 'ACTIVE' | 'PENDING' | 'APPROVED' | 'REJECTED'

export const VERIFICATION_DOCUMENT_TYPES = [
  'GOVERNMENT_ID',
  'LICENSE_OR_REGISTRATION',
  'APPOINTMENT_OR_EMPLOYMENT_PROOF',
  'OTHER',
] as const
export type VerificationDocumentType = (typeof VERIFICATION_DOCUMENT_TYPES)[number]

export interface VerificationDocument {
  id: string
  document_type: VerificationDocumentType
  original_filename: string | null
  uploaded_at: string
}

// PHASE 2 (2026), item 7: one row of the admin verification dashboard —
// everything an admin needs to review a professional application.
export interface ApplicationSummary {
  profile_id: string
  full_name: string
  email: string | null
  phone_number: string | null
  role: Role
  status: VerificationStatus
  rejection_reason: string | null
  address_district: string | null
  address_state: string | null
  primary_district: string | null
  service_areas: string[]
  department: string | null
  designation: string | null
  professional_id_number: string | null
  documents: VerificationDocument[]
  submitted_at: string | null
  reviewed_at: string | null
}

// ---------------------------------------------------------------------------
/**
 * One settlement from the OpenStreetMap-sourced gazetteer.
 *
 * `id` is what case assignment compares — a case's village against a
 * professional's service areas, as IDs. It is null for a suggestion that came
 * from names already on file (the fallback used when the gazetteer cannot be
 * reached), so callers must handle a null id rather than assume one.
 *
 * `latitude`/`longitude` are the settlement's published centre, used to open
 * the location picker in the right place. They are not anybody's farm.
 */
export interface Village {
  id: string | null
  name: string
  state: string
  district: string
  latitude: number | null
  longitude: number | null
  place_type: string | null
}

/**
 * One village a Veterinarian/Para-Vet declares they will cover.
 *
 * `village_id` is the identity the backend matches a case against; `name` is
 * for display, and is the only thing available for a village the gazetteer
 * does not list (id `null`, matched by name — the weaker path, kept so a
 * professional in a hamlet OpenStreetMap has never mapped can still
 * register).
 */
export interface ServiceVillage {
  name: string
  village_id: string | null
}

// An address the caller enters for themselves or for the record they are
// creating — never a value picked from a dropdown of other users' saved
// locations (see backend app/models/reference.py's AddressInput docstring).
// The village may now be chosen from the gazetteer, which is reference data
// about places and not a directory of anybody's address.
export interface Address {
  village: string
  /** Locality/area within the village or city. Optional, but it is what
   *  disambiguates a repeated village name — there is more than one
   *  Gandamguda in Ranga Reddy district. */
  locality?: string | null
  /** Mandal / block / tehsil, where the state uses one. */
  block?: string | null
  district: string
  state: string
  /** Six-digit Indian PIN code. Optional, and the single most useful field
   *  for resolving an address to the right point on the map. */
  pincode?: string | null
  /** Gazetteer link for the chosen village. This — not the village text — is
   *  what case assignment matches on. Null when the village was typed by
   *  hand or is not in the gazetteer. */
  village_id?: string | null
  /** The user's own dropped pin. Personal to this record (a farm, a clinic,
   *  an incident site), never written to the shared village row. Both or
   *  neither: half a coordinate is not a position. */
  latitude?: number | null
  longitude?: number | null
}

export interface Profile {
  id: string
  full_name: string
  role: Role
  preferred_language: string
  // Internal id, kept only because a couple of endpoints (weather) still
  // key off it — never used to pick from a list of other users' locations.
  location_id: string | null
  // PHASE 1 (item 3, "prototype location rule"): the caller's own address,
  // set once at registration — display-only from here on, never editable
  // again (see MyProfilePage, which no longer sends this back).
  address: LocationOption | null
  // Mandatory for every role as of this pass — still nullable in the
  // TypeScript type only to tolerate a profile row from before this change.
  phone_number: string | null
  // PHASE 1 (items 7/9/10): registered once at signup, display-only.
  // VETERINARIAN/PARA_VET: their one primary district + up to 5
  // service-area villages. OFFICIAL: primary_district doubles as their
  // single jurisdiction district; service_areas is always empty for them.
  // All four are null/empty for FARMER, and for any account that predates
  // this phase (the existing "unscoped, sees everything" fallback).
  primary_district: string | null
  service_areas: string[]
  department: string | null
  designation: string | null
  professional_id_number: string | null
  /** This person's own pinned position — a farmer's farm, a vet or
   *  para-vet's clinic/base. Distinct from `address`, whose `locations` row
   *  is shared by everyone in the village and so can never hold one
   *  person's pin. Null when they never pinned; never back-filled with a
   *  centroid, because "roughly the village" is a different claim. */
  latitude: number | null
  longitude: number | null
  coordinate_precision: string | null
  // PHASE 2 (2026), items 4/5: see VerificationStatus. Always "ACTIVE" for
  // FARMER/ADMIN.
  verification_status: VerificationStatus
  rejection_reason: string | null
  email: string | null
  created_at?: string
}

// PHASE 1 (item 3): address is no longer accepted here — a registered
// address is set once at signup and is display-only afterward. Only name,
// language and phone stay self-service (see AuthContext.updateProfile).
export interface ProfileUpdateInput {
  full_name: string
  preferred_language: string
  phone_number: string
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
  locality?: string | null
  block: string | null
  district: string
  state: string
  pincode?: string | null
  /** Gazetteer identity of the village, resolved server-side when the row
   *  was created. Optional because rows predating the gazetteer have none —
   *  those fall back to name matching. */
  village_id?: string | null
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
  /** Kilometres from this professional's own pinned base to the case.
   *  `null` means unknown — one of the two points has no coordinate — and
   *  is shown as nothing at all rather than as a large number, because
   *  "unknown" and "far" are different things. Orders cases that already
   *  tie on priority and severity; it never decides who is eligible. */
  distance_km?: number | null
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

// ---------------------------------------------------------------------------
// Phase 7: Weather & Environmental Intelligence
// ---------------------------------------------------------------------------

// One real reading for a location -- `observed_at` may be older than "now"
// (a stale-cache fallback), so it's always shown alongside the numbers
// rather than implying this is necessarily live. All fields except
// `observed_at` are optional because a real provider can legitimately
// return a partial reading.
// PHASE 1 (item 5): `source` says which tier of the required
// exact -> district -> state/regional fallback chain this reading actually
// came from. 'EXACT' (live or a stale-but-real past reading for this exact
// location) is the normal case; 'DISTRICT'/'STATE' mean this location had
// no reading of its own and a real, recent reading from a nearby location
// was shown instead -- still genuine data, never fabricated, just coarser.
export type WeatherSource = 'EXACT' | 'DISTRICT' | 'STATE'

export interface WeatherSnapshot {
  location_id: string
  temperature_c: number | null
  humidity_percent: number | null
  rainfall_mm: number | null
  weather_condition: string | null
  observed_at: string
  source: WeatherSource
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
/**
 * A livestock health risk that current weather may make more likely.
 *
 * Contextual, never diagnostic — see the backend's WeatherHealthRisk. It is
 * completely separate from triage: weather never moves an animal's or a
 * village's risk level, and nothing here reads a health report.
 */
export interface WeatherHealthRisk {
  code: string
  title: string
  /** Phrased as possibility ("may increase the risk of…"), never as fact. */
  message: string
  /** The reading that raised it, e.g. "Humidity around 86%". */
  because: string
}

export interface WeatherContext {
  location_id: string
  weather: WeatherSnapshot | null
  advisories: EnvironmentalAdvisory[]
  /** Empty when conditions are unremarkable — a real answer, not a gap. */
  health_risks: WeatherHealthRisk[]
  unavailable_reason: string | null
}

// ---------------------------------------------------------------------------
// Environmental TRENDS — the official surveillance view of the same data
// ---------------------------------------------------------------------------
//
// The two weather surfaces in this app answer different questions and are
// deliberately different shapes:
//
//   WeatherContext     "what is it like at this location right now"
//                      -> Farmer dashboard only.
//   EnvironmentalTrends "what have conditions been doing across this
//                      jurisdiction over the same window as the disease
//                      trends beside it" -> Official Trends & Analytics only.
//
// No other page in the app renders weather at all.

/** One day of aggregated readings. A day with no reading is ABSENT from the
 *  series — never present with zeroes. (The report-count chart beside it
 *  does zero-fill, quite correctly: a day with no reports really had zero
 *  reports. A day with no thermometer reading did not have a temperature of
 *  zero, and putting one on a surveillance screen would be inventing data.) */
export interface DailyEnvironment {
  date: string
  avg_temperature_c: number | null
  min_temperature_c: number | null
  max_temperature_c: number | null
  avg_humidity_percent: number | null
  /** The largest single reading that day, never a sum — each observation
   *  already describes recent rainfall for its own location. */
  max_rainfall_mm: number | null
  observation_count: number
  location_count: number
}

export interface EnvironmentalConditionCount {
  condition: string
  count: number
}

/** How persistent and how widespread one weather-linked health risk has been
 *  across the window. Same thresholds as the farmer-facing advisory,
 *  aggregated instead of instantaneous — and, like everything weather in this
 *  system, contextual only: it never moves a triage or community risk level. */
export interface EnvironmentalRiskTrend {
  code: string
  title: string
  message: string
  days_present: number
  location_count: number
  first_seen: string
  last_seen: string
}

export interface EnvironmentalTrends {
  window_days: number
  daily: DailyEnvironment[]
  condition_distribution: EnvironmentalConditionCount[]
  risk_trends: EnvironmentalRiskTrend[]
  observation_count: number
  observed_location_count: number
  /** null for an unscoped (nationwide) official — no denominator to report
   *  coverage against. */
  jurisdiction_location_count: number | null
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
  // PHASE 1 (item 9): a third structured intervention category alongside
  // vaccination and first-aid/bandaging-dressing above.
  other_treatment_given: boolean
  other_treatment_details?: string | null
  other_treatment_date?: string | null
}

// ---------------------------------------------------------------------------
// Req #14: in-app notifications
// ---------------------------------------------------------------------------

export type NotificationType = 'CASE_UPDATE' | 'ALERT' | 'TRIAGE_RESULT' | 'VACCINATION_REMINDER' | 'GENERAL'

export interface NotificationItem {
  id: string
  type: NotificationType
  // Always the real, plain-English fallback text — see title_key/message_key
  // below and NotificationBell.tsx's renderTitle/renderMessage.
  title: string
  message: string
  is_read: boolean
  // When set, the frontend can link straight through to the underlying
  // case (role-aware — see notificationMeta.ts) or alert. Never both at
  // once in practice, but the type allows either or neither.
  related_report_id: string | null
  related_alert_id: string | null
  created_at: string
  // FINAL REMAINING FIXES pass (issue #3): an i18n key (under
  // notifications.messages.* — see en/hi/te.json) plus the values to
  // interpolate into it, so this notification's own title/message can be
  // rendered through the same t() every other string in the app uses.
  // Both null on notifications created before this pass, and on the
  // handful of notification types that deliberately keep plain text (a
  // person's own free-typed reason/notes can't be machine-translated) —
  // NotificationBell.tsx falls back to the raw title/message above
  // whenever either key is missing.
  title_key: string | null
  message_key: string | null
  params: Record<string, string | number> | null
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

/**
 * The most severe COMMUNITY alert level active in an area, or null when
 * there is no active alert. Note this is the community engine's own
 * three-value scale, deliberately NOT the four-value individual triage
 * scale — the map colours from the engine's classification rather than
 * re-deriving severity from raw counts. See the backend's
 * surveillance_engine.py for why the two scales are separate.
 */
export type CommunityAlertLevel = 'LOW' | 'MEDIUM' | 'HIGH'

/** How precise a stored coordinate is — see weather_service's resolution
 *  ladder on the backend, which writes this alongside the coordinate. */
export type CoordinatePrecision = 'EXACT' | 'DISTRICT' | 'STATE'

export interface VillageRisk {
  village: string
  district: string
  block: string | null
  /** Coordinates on file, or null. Never invented — a location with no
   *  coordinate at all is listed but not plotted. */
  latitude: number | null
  longitude: number | null
  /** How precise that coordinate is. Most small Indian villages cannot be
   *  geocoded, so the point may be the district's or the state's published
   *  centroid standing in. The map MUST draw the coarse ones differently
   *  and say so — a state centroid rendered as a village marker would put
   *  an outbreak in the wrong place. */
  coordinate_precision: CoordinatePrecision | null
  report_count: number
  /** Independent households that reported here. This, not report_count,
   *  drives the risk score: one farmer filing ten reports is one farm. */
  reporter_count: number
  high_urgent_count: number
  active_alert_count: number
  max_alert_level: CommunityAlertLevel | null
  risk_score: number
}

export interface BlockRisk {
  block: string | null
  report_count: number
  reporter_count: number
  high_urgent_count: number
  active_alert_count: number
  max_alert_level: CommunityAlertLevel | null
  risk_score: number
  villages: VillageRisk[]
}

export interface DistrictRisk {
  district: string
  /** Which State/UT this district belongs to — district names repeat across
   *  India, so the name alone does not identify one. */
  state: string
  rank: number
  report_count: number
  reporter_count: number
  high_urgent_count: number
  active_alert_count: number
  /** Villages with any activity, and how many of those carry an alert.
   *  Spread across villages is the district-level signal. */
  village_count: number
  affected_village_count: number
  max_alert_level: CommunityAlertLevel | null
  risk_score: number
  blocks: BlockRisk[]
}

export interface StateRisk {
  state: string
  rank: number
  /** Approximate state centroid, for positioning only. */
  latitude: number | null
  longitude: number | null
  report_count: number
  reporter_count: number
  high_urgent_count: number
  active_alert_count: number
  district_count: number
  affected_district_count: number
  max_alert_level: CommunityAlertLevel | null
  risk_score: number
  districts: DistrictRisk[]
}

export interface GeospatialRiskData {
  window_days: number
  /** True once at least one village in the result has real geocoded
   *  coordinates — an honest signal about what the map can plot, not a
   *  licence to invent positions for the rest. */
  has_coordinates: boolean
  /** Flat ranked districts (the drill-down table). */
  districts: DistrictRisk[]
  /** The same activity grouped State -> District -> Village, which is what
   *  the map draws. Both views read the same numbers. */
  states: StateRisk[]
}


/**
 * One Indian State/UT and its districts, from the backend's bundled
 * reference snapshot (GET /reference/admin-areas).
 *
 * This is static reference data, not user data — it is deliberately NOT the
 * old "every saved location" directory, which was removed for privacy.
 * `latitude`/`longitude` are an approximate state centroid, used only to
 * position the state on the risk map.
 */
export interface AdminArea {
  name: string
  latitude: number
  longitude: number
  districts: string[]
}
