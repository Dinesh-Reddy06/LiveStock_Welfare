import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'

import {
  useMarkAllNotificationsRead,
  useMarkNotificationRead,
  useNotifications,
  useUnreadCount,
} from '../api/hooks'
import { useAuth } from '../context/AuthContext'
import type { NotificationItem } from '../types'
import { alertLinkForRole, formatRelativeTime, NOTIFICATION_TYPE_ICON, reportLinkForRole } from '../utils/notificationMeta'
import Icon from './Icon'

// Req #14 — self-contained notification inbox: unread badge in the header,
// a dropdown panel with the most recent notifications, mark-one/mark-all
// read. Polls the lightweight unread-count endpoint on an interval rather
// than opening a websocket/SSE connection — this backend has no push
// transport, and a hackathon-scale poll is a reasonable, honest substitute
// for real-time (never presented as "live").
//
// PERFORMANCE: the poll used to be a hand-rolled setInterval in an effect
// keyed on the `profile` OBJECT. Because the profile was re-fetched (and so
// re-created) on every auth event — including every tab focus — that effect
// tore itself down and fired an extra request each time. It is now a React
// Query `refetchInterval`, which additionally pauses entirely while the tab
// is hidden, so a backgrounded tab stops spending the user's data.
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
const POLL_INTERVAL_MS = 60_000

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
  const containerRef = useRef<HTMLDivElement>(null)

  // The badge polls; the list is only fetched once the panel is actually
  // opened, and is then cached — reopening the panel is instant.
  const { data: unread } = useUnreadCount(Boolean(profile), POLL_INTERVAL_MS)
  const { data: items = [], isFetching, isError } = useNotifications(open)
  const markRead = useMarkNotificationRead()
  const markAllRead = useMarkAllNotificationsRead()

  const unreadCount = unread?.unread_count ?? 0
  const loading = open && isFetching && items.length === 0
  const [actionError, setActionError] = useState<string | null>(null)
  const error = actionError ?? (open && isError ? t('notifications.loadError') : null)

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

  // Opening the panel is what enables the list query — the list is never
  // fetched for a user who never opens the bell.
  function handleToggle() {
    setActionError(null)
    setOpen((prev) => !prev)
  }

  async function handleMarkAllRead() {
    setActionError(null)
    try {
      await markAllRead.mutateAsync()
    } catch {
      setActionError(t('notifications.markAllError'))
    }
  }

  function handleSelect(notification: NotificationItem) {
    if (!notification.is_read) {
      // Optimistic (see useMarkNotificationRead): the row and the badge
      // update instantly and roll back on failure, so a slow link never
      // blocks navigating to the linked case/alert.
      markRead.mutate(notification.id)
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
        onClick={handleToggle}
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
                      onClick={() => handleSelect(notification)}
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
