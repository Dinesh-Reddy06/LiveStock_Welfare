import { useTranslation } from 'react-i18next'

/**
 * The only full-screen loading state left in the application.
 *
 * It appears exactly once, on a cold start, while we establish whether there
 * is a session and whose profile it belongs to — genuinely nothing can be
 * rendered before that is known. Everything after that point uses localized,
 * in-place loading (a skeleton, a dimmed list, a spinner inside one card) so
 * the surrounding page never disappears.
 *
 * In particular this must never render again on a tab focus or token
 * refresh: AuthContext keys profile loading off the user id precisely so a
 * refresh for the user we already have is a no-op. See its `applySession`.
 */
export default function AppBootSplash() {
  const { t } = useTranslation()
  return (
    <div className="app-boot-splash" role="status" aria-live="polite">
      <span className="app-boot-splash-spinner" aria-hidden="true" />
      <p>{t('common.loading')}</p>
    </div>
  )
}
