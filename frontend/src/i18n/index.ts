import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import tr from '../locales/tr.json'

// All UI text lives in src/locales/<lang>.json. To add English: create en.json with the
// same keys, add it to `resources`, and switch with i18n.changeLanguage('en').
export const EXCALIDRAW_LANG: Record<string, string> = { tr: 'tr-TR', en: 'en' }

void i18n.use(initReactI18next).init({
  resources: { tr: { translation: tr } },
  lng: 'tr',
  fallbackLng: 'tr',
  interpolation: { escapeValue: false },
})

export default i18n
