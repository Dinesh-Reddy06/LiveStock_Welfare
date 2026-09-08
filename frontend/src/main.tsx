import { QueryClientProvider } from '@tanstack/react-query'
import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'

import { queryClient } from './api/queryClient'
import App from './App'
import ErrorBoundary from './components/ErrorBoundary'
import './i18n'
import './styles.css'

const rootElement = document.getElementById('root')
if (!rootElement) throw new Error('#root element not found')

ReactDOM.createRoot(rootElement).render(
  <React.StrictMode>
    {/* One shared data cache for the whole app: this is what makes
        navigating back to an already-visited page instant instead of a
        fresh round of requests. See api/queryClient.ts for the policy. */}
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        {/* ROOT boundary. App has its own, keyed on the route, which is the
            one that normally catches things and lets the user navigate
            away. This outer one exists because that inner boundary sits
            below AuthProvider and inside the router — so a failure in
            either of those, or in the query client, would sail past it and
            unmount everything. Anything reaching here shows a message
            instead of a white screen. */}
        <ErrorBoundary>
          <App />
        </ErrorBoundary>
      </BrowserRouter>
    </QueryClientProvider>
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
