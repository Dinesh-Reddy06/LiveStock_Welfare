import { apiClient } from '../api/apiClient'
import type { Address, HealthReportResponse } from '../types'

// Offline health-report queue (part of the PWA requirement) — lets a
// farmer submit a report while genuinely offline without losing it or
// faking a result. A queued report is NOT a submitted one: it has no
// server id, no real triage result (triage is the backend's rule engine —
// never computed or guessed on the client), and is clearly labeled
// "Pending sync" everywhere it's shown (see MyReportsPage.tsx) until the
// real POST /health-reports succeeds. Photos/videos are never queued —
// only the report itself; attaching media is offered again once the
// report has actually been submitted (same as an ordinary failed upload
// already works today, see ReportHealthIssue.tsx).
const STORAGE_KEY = 'offline-report-queue.v1'

export interface QueuedHealthReportPayload {
  animal_type: string
  affected_count: number
  death_count: number
  // FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS (2026): the incident
  // location is now the free-text address the farmer typed for this
  // report, not an id picked from a directory of every saved location
  // (see backend app/models/health_report.py's HealthReportCreate).
  address: Address
  symptom_ids: string[]
  condition_trend: string
  description: string | null
  animal_id: string | null
  herd_id: string | null
}

export interface QueuedHealthReport {
  localId: string
  payload: QueuedHealthReportPayload
  // Snapshot display text, captured at queue time from data already loaded
  // in the report form — so the pending item can be shown in My Reports
  // without re-fetching reference data that may have since changed.
  locationLabel: string
  queuedAt: string
  lastError: string | null
}

function readAll(): QueuedHealthReport[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed : []
  } catch {
    // Corrupt or inaccessible storage — treat as empty rather than throwing,
    // this queue is a convenience, never a hard dependency.
    return []
  }
}

function writeAll(items: QueuedHealthReport[]): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(items))
  } catch {
    // Best-effort — e.g. storage full or disabled. The farmer's in-progress
    // submit still gets a clear error from the caller in this case.
  }
}

export function listQueuedReports(): QueuedHealthReport[] {
  return readAll().sort((a, b) => (a.queuedAt < b.queuedAt ? 1 : -1))
}

export function queuedReportCount(): number {
  return readAll().length
}

export function enqueueReport(
  payload: QueuedHealthReportPayload,
  locationLabel: string,
): QueuedHealthReport {
  const item: QueuedHealthReport = {
    localId: `local-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    payload,
    locationLabel,
    queuedAt: new Date().toISOString(),
    lastError: null,
  }
  writeAll([...readAll(), item])
  return item
}

export function removeQueuedReport(localId: string): void {
  writeAll(readAll().filter((item) => item.localId !== localId))
}

export function markQueuedReportError(localId: string, message: string): void {
  writeAll(readAll().map((item) => (item.localId === localId ? { ...item, lastError: message } : item)))
}

export interface SyncOutcome {
  submitted: number
  stillPending: number
}

/** Attempt to actually submit every queued report, in queue order, one at a
 * time. A report that fails (still offline, or a real server rejection)
 * stays queued with its error recorded and does NOT block the ones after
 * it — an unrelated bad symptom_id on one report shouldn't strand the
 * rest. Never invents a triage result; each success is a real
 * POST /health-reports response, exactly as if submitted online. */
export async function syncQueuedReports(): Promise<SyncOutcome> {
  const pending = listQueuedReports()
  let submitted = 0
  for (const item of pending) {
    try {
      await apiClient.post<HealthReportResponse>('/health-reports', item.payload)
      removeQueuedReport(item.localId)
      submitted += 1
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not submit this report yet.'
      markQueuedReportError(item.localId, message)
    }
  }
  return { submitted, stillPending: queuedReportCount() }
}
