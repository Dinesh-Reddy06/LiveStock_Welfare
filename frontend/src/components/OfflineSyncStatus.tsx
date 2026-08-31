import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useAuth } from '../context/AuthContext'
import { queuedReportCount, syncQueuedReports } from '../utils/offlineQueue'
import { useOnlineStatus } from '../utils/useOnlineStatus'
import Icon from './Icon'

/**
 * PWA offline report queue — the small persistent status strip that makes
 * the "local vs. submitted" distinction visible app-wide (My Reports also
 * shows each pending report individually — see MyReportsPage.tsx). Only
 * farmers ever queue a report (see ReportHealthIssue.tsx), so this renders
 * nothing for any other role or when the queue is empty.
 */
export default function OfflineSyncStatus() {
  const { t } = useTranslation()
  const { profile } = useAuth()
  const online = useOnlineStatus()
  const [pendingCount, setPendingCount] = useState(0)
  const [syncing, setSyncing] = useState(false)

  const refreshCount = useCallback(() => {
    setPendingCount(queuedReportCount())
  }, [])

  const trySync = useCallback(async () => {
    if (!navigator.onLine || syncing) return
    setSyncing(true)
    try {
      await syncQueuedReports()
    } finally {
      setSyncing(false)
      refreshCount()
    }
  }, [refreshCount, syncing])

  useEffect(() => {
    refreshCount()
    // Also catch queue changes made by this same tab's ReportHealthIssue
    // submit — localStorage's own "storage" event only fires for OTHER
    // tabs, so re-check on focus too.
    window.addEventListener('focus', refreshCount)
    return () => window.removeEventListener('focus', refreshCount)
  }, [refreshCount])

  useEffect(() => {
    if (online) void trySync()
    // Intentionally only re-runs when connectivity flips back on — trySync
    // itself is stable enough per render that re-running it on every
    // pendingCount change would just re-check needlessly.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [online])

  if (profile?.role !== 'FARMER' || pendingCount === 0) return null

  return (
    <div className="offline-sync-status" role="status">
      <Icon name={online ? 'refresh' : 'cloud'} size={15} />
      {!online && <span>{t('offlineSync.savedOffline', { count: pendingCount })}</span>}
      {online && syncing && <span>{t('offlineSync.syncing', { count: pendingCount })}</span>}
      {online && !syncing && (
        <span>
          {t('offlineSync.waitingToSync', { count: pendingCount })}{' '}
          <button type="button" className="button-link" onClick={() => void trySync()}>
            {t('offlineSync.retryNow')}
          </button>
        </span>
      )}
    </div>
  )
}
