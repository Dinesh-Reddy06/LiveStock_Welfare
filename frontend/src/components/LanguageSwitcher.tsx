import { useTranslation } from 'react-i18next'

import Icon from './Icon'

const LANGUAGES = [
  { code: 'en', label: 'English' },
  { code: 'te', label: 'తెలుగు' },
  { code: 'hi', label: 'हिन्दी' },
]

export default function LanguageSwitcher() {
  const { i18n } = useTranslation()

  return (
    <label className="language-switcher">
      <Icon name="globe" size={16} />
      <select
        aria-label="Language"
        value={i18n.language}
        onChange={(e) => void i18n.changeLanguage(e.target.value)}
      >
        {LANGUAGES.map((lang) => (
          <option key={lang.code} value={lang.code}>
            {lang.label}
          </option>
        ))}
      </select>
    </label>
  )
}
