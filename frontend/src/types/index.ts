export type Role = 'FARMER' | 'VETERINARIAN' | 'FIELD_WORKER' | 'OFFICIAL'

export interface Profile {
  id: string
  full_name: string
  role: Role
  preferred_language: string
  location_id: string | null
  // Optional contact number, self-reported. Only ever returned to the
  // profile's owner (GET/POST/PUT /profiles/me) — no other endpoint
  // includes it yet.
  phone_number: string | null
  created_at?: string
}

export interface ProfileUpdateInput {
  full_name: string
  preferred_language: string
  location_id: string | null
  phone_number: string | null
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
  created_at?: string
}

export interface AnimalInput {
  animal_type: AnimalType
  location_id: string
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
  created_at?: string
}

export interface HerdInput {
  animal_type: AnimalType
  location_id: string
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

export interface CaseUpdate {
  id: string
  status: ReportStatus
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
