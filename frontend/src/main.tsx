import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'

import App from './App'
import './i18n'
import './styles.css'

const rootElement = document.getElementById('root')
if (!rootElement) throw new Error('#root element not found')

ReactDOM.createRoot(rootElement).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>,
)

// PWA: register the app-shell service worker (see public/sw.js) so the app
// can be opened while offline. Registration failure is non-fatal — the app
// works fully online either way; this is progressive enhancement, same
// spirit as the Google Fonts <link> in index.html.
if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch((err) => {
      console.warn('Service worker registration failed:', err)
    })
  })
}
