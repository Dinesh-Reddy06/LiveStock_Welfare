import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'

import { apiClient } from '../api/apiClient'
import { useAuth } from '../context/AuthContext'
import type { NotificationItem, UnreadCount } from '../types'
import { alertLinkForRole, formatRelativeTime, NOTIFICATION_TYPE_ICON, reportLinkForRole } from '../utils/notificationMeta'
import Icon from './Icon'

// Req #14 — self-contained notification inbox: unread badge in the header,
// a dropdown panel with the most recent notifications, mark-one/mark-all
// read. Polls the lightweight unread-count endpoint on an interval rather
// than opening a websocket/SSE connection — this backend has no push
// transport, and a hackathon-scale poll is a reasonable, honest substitute
// for real-time (never presented as "live").
//
// FINAL REMAINING FIXES pass (issue #3): notification `title`/`message`
// used to be generated and stored as plain English text server-side at
// write time (see notification_service.py), with no key this UI's i18n
// system could translate — this chrome (headings, buttons, empty/error
// states) was already fully translated, but a notification's own content
// stayed English regardless of the selected language. The backend now
// optionally also sends `title_key`/`message_key`/`params` alongside the
// always-present plain-English fallback; renderTitle/renderMessage below
// use the key (through the SAME t() this component already calls for
// everything else) whenever one is present, and fall back to the raw text
// otherwise — so older notifications, and the few types that deliberately
// keep plain text (a person's own free-typed reason/notes can't be
// machine-translated), keep rendering exactly as before.
const POLL_INTERVAL_MS = 30_000

function renderTitle(t: TFunction, notification: NotificationItem): string {
  if (notification.title_key) {
    return t(notification.title_key, { ...notification.params, defaultValue: notification.title })
  }
  return notification.title
}

function renderMessage(t: TFunction, notification: NotificationItem): string {
  if (notification.message_key) {
    return t(notification.message_key, { ...notification.params, defaultValue: notification.message })
  }
  return notification.message
}

export default function NotificationBell() {
  const { t } = useTranslation()
  const { profile } = useAuth()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<NotificationItem[]>([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const containerRef = useRef<HTMLDivElement>(null)

  const refreshUnreadCount = useCallback(async () => {
    try {
      const { unread_count } = await apiClient.get<UnreadCount>('/notifications/me/unread-count')
      setUnreadCount(unread_count)
    } catch {
      // Best-effort — a failed poll shouldn't surface an error banner for
      // something this peripheral; it just tries again next interval.
    }
  }, [])

  useEffect(() => {
    if (!profile) return
    void refreshUnreadCount()
    const interval = setInterval(() => void refreshUnreadCount(), POLL_INTERVAL_MS)
    return () => clearInterval(interval)
  }, [profile, refreshUnreadCount])

  // Close on outside click / Escape, same pattern as any lightweight popover.
  useEffect(() => {
    if (!open) return
    function handlePointerDown(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [open])

  async function handleToggle() {
    const next = !open
    setOpen(next)
    if (next) {
      setLoading(true)
      setError(null)
      try {
        const list = await apiClient.get<NotificationItem[]>('/notifications/me')
        setItems(list)
      } catch {
        setError(t('notifications.loadError'))
      } finally {
        setLoading(false)
      }
    }
  }

  async function handleMarkAllRead() {
    try {
      await apiClient.put<UnreadCount>('/notifications/read-all', {})
      setItems((prev) => prev.map((n) => ({ ...n, is_read: true })))
      setUnreadCount(0)
    } catch {
      setError(t('notifications.markAllError'))
    }
  }

  async function handleSelect(notification: NotificationItem) {
    if (!notification.is_read) {
      // Optimistic — the inbox itself is low-stakes, and a failed
      // mark-read shouldn't block navigating to the linked case/alert.
      setItems((prev) => prev.map((n) => (n.id === notification.id ? { ...n, is_read: true } : n)))
      setUnreadCount((prev) => Math.max(0, prev - 1))
      apiClient.put(`/notifications/${notification.id}/read`, {}).catch(() => {
        /* best-effort, see above */
      })
    }

    const link =
      (notification.related_report_id && reportLinkForRole(profile?.role, notification.related_report_id)) ||
      (notification.related_alert_id && alertLinkForRole(profile?.role, notification.related_alert_id))
    setOpen(false)
    if (link) navigate(link)
  }

  if (!profile) return null

  return (
    <div className="notification-bell" ref={containerRef}>
      <button
        type="button"
        className="notification-bell-trigger"
        aria-label={unreadCount > 0 ? t('notifications.bellAriaUnread', { count: unreadCount }) : t('notifications.bellAria')}
        aria-expanded={open}
        onClick={() => void handleToggle()}
      >
        <Icon name="bell" size={19} />
        {unreadCount > 0 && (
          <span className="notification-bell-badge">{unreadCount > 9 ? '9+' : unreadCount}</span>
        )}
      </button>

      {open && (
        <div className="notification-panel" role="menu">
          <div className="notification-panel-header">
            <span>{t('notifications.heading')}</span>
            {unreadCount > 0 && (
              <button type="button" className="button-link" onClick={() => void handleMarkAllRead()}>
                {t('notifications.markAllRead')}
              </button>
            )}
          </div>

          {loading && <p className="loading-text">{t('common.loading')}</p>}
          {error && <p className="notification-panel-error">{error}</p>}

          {!loading && !error && items.length === 0 && (
            <p className="notification-panel-empty">{t('notifications.empty')}</p>
          )}

          {!loading && items.length > 0 && (
            <ul className="notification-list">
              {items.map((notification) => {
                const linkable =
                  Boolean(notification.related_report_id && reportLinkForRole(profile?.role, notification.related_report_id)) ||
                  Boolean(notification.related_alert_id && alertLinkForRole(profile?.role, notification.related_alert_id))
                return (
                  <li key={notification.id}>
                    <button
                      type="button"
                      className={`notification-item${notification.is_read ? '' : ' notification-item-unread'}`}
                      onClick={() => void handleSelect(notification)}
                    >
                      <span className="notification-item-icon">
                        <Icon name={NOTIFICATION_TYPE_ICON[notification.type]} size={16} />
                      </span>
                      <span className="notification-item-body">
                        <span className="notification-item-title">{renderTitle(t, notification)}</span>
                        <span className="notification-item-message">{renderMessage(t, notification)}</span>
                        <span className="notification-item-when">{formatRelativeTime(notification.created_at)}</span>
                      </span>
                      {!notification.is_read && <span className="notification-item-dot" aria-hidden="true" />}
                      {linkable && <Icon name="chevronRight" size={14} className="notification-item-chevron" />}
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}
