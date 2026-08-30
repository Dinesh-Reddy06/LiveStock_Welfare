import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'

import en from './en.json'
import hi from './hi.json'
import te from './te.json'

// Milestone 1 scaffolds multilingual support end-to-end (README §11) rather
// than bolting it on later: symptom codes are already standardized
// (FEVER, COUGH, ...) independent of display language, and this i18n setup
// is wired into the app shell (see components/LanguageSwitcher.tsx). Full
// string coverage of every screen, and native-speaker review of the te/hi
// translations below, are follow-up work — these are a reasonable first
// pass, not verified translations.
void i18n.use(initReactI18next).init({
  resources: {
    en: { translation: en },
    te: { translation: te },
    hi: { translation: hi },
  },
  lng: 'en',
  fallbackLng: 'en',
  interpolation: { escapeValue: false },
})

export default i18n
