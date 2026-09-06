import type { TFunction } from 'i18next'

/**
 * PHASE 1 (item 6): symptom/category CODES stay stable, internal enum-style
 * strings ("FEVER", "RESPIRATORY", ...) on the wire and in the database —
 * that's what the Triage/Surveillance engines and clustering key off, and
 * it must never change. What was missing was a DISPLAY label for them: the
 * UI used to render `symptom.code`/`symptom.category` verbatim, in every
 * language, which is why switching to Hindi/Telugu (or even staying in
 * English) showed raw keys like "FEVER" instead of a real word.
 *
 * `symptom.<CODE>` / `symptomCategory.<CATEGORY>` translation keys (see
 * i18n/en.json, hi.json, te.json) cover every symptom this app currently
 * seeds/tests with. A code added on the backend later that has no matching
 * translation key yet still degrades to a readable, humanized version of
 * the code (`"LOSS_OF_APPETITE"` -> `"Loss of appetite"`) instead of a raw
 * enum string — so this can never regress to showing an ALL_CAPS key again,
 * even for a symptom this file doesn't know about yet.
 */
function humanize(code: string): string {
  return code
    .toLowerCase()
    .split('_')
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ')
}

export function symptomLabel(t: TFunction, code: string): string {
  if (!code) return ''
  return t(`symptom.${code}`, { defaultValue: humanize(code) })
}

export function symptomCategoryLabel(t: TFunction, category: string | null | undefined): string {
  if (!category) return ''
  return t(`symptomCategory.${category}`, { defaultValue: humanize(category) })
}
