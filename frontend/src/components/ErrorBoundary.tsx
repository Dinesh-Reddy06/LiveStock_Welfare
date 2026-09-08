import { Component, type ErrorInfo, type ReactNode } from 'react'

interface ErrorBoundaryProps {
  children: ReactNode
  /**
   * Changing this value resets the boundary. The router passes the current
   * pathname, so navigating away from a broken screen recovers instead of
   * leaving the user stuck on an error page with no way out.
   */
  resetKey?: string
}

interface ErrorBoundaryState {
  error: Error | null
}

/**
 * The last line of defence against a blank page.
 *
 * WHY THIS EXISTS
 * ---------------
 * This application had no error boundary at all. React's behaviour when a
 * render throws and nothing catches it is to unmount the entire tree — so
 * any error anywhere produced a completely white screen with no message, no
 * recovery, and nothing in the UI to indicate what happened. That is what
 * users were seeing intermittently on a first navigation or right after
 * submitting a form.
 *
 * Note that `<Suspense>` does NOT do this job. Suspense handles a component
 * that is *waiting*; an error boundary handles one that has *failed*. A
 * rejected `React.lazy` import throws right past every Suspense boundary and
 * keeps going until an error boundary catches it, or until it reaches the
 * root and takes the whole app down with it.
 *
 * CHUNK ERRORS ARE CALLED OUT SEPARATELY because they are both the most
 * likely error here and the most recoverable: the code for a page failed to
 * download, the app itself is fine, and simply trying again usually works.
 * Telling someone "this page could not be loaded, try again" is honest and
 * actionable; showing them a blank screen is neither.
 *
 * This is deliberately NOT an automatic page reload. A forced reload hides
 * the failure, loses whatever the user had typed, and — if the error is
 * deterministic rather than transient — produces an infinite reload loop.
 * Retry is offered as a button the user presses.
 */
export default class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error }
  }

  componentDidUpdate(prevProps: ErrorBoundaryProps) {
    // Navigating somewhere else clears the error, so one broken route never
    // traps the user in the whole application.
    if (this.state.error && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ error: null })
    }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // Always logged. The blank-page bug was invisible partly because the
    // failure that caused it was being discarded without a trace.
    console.error('[ErrorBoundary] a render failed', error, info.componentStack)
  }

  private handleRetry = () => {
    // Remount the subtree. For a failed chunk this genuinely re-attempts the
    // download, because lazyRoute does not cache a rejected import.
    this.setState({ error: null })
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children

    // A failed dynamic import surfaces under several messages depending on
    // the browser and the bundler, so match on the family rather than on one
    // exact string.
    const message = `${error.name}: ${error.message}`
    const isChunkError = /loading chunk|dynamically imported module|failed to fetch|importing a module script/i.test(
      message,
    )

    return (
      <div className="app-error" role="alert">
        <h1>{isChunkError ? 'This page could not be loaded' : 'Something went wrong'}</h1>
        <p>
          {isChunkError
            ? 'The code for this page did not download. This is usually a temporary network problem.'
            : 'An unexpected error stopped this page from rendering. Nothing you have already saved is affected.'}
        </p>
        <div className="app-error-actions">
          <button type="button" onClick={this.handleRetry}>
            Try again
          </button>
        </div>
        {/* The actual message, available but not shouted. Someone reporting
            this needs to be able to say what it said. */}
        <details className="app-error-details">
          <summary>Technical details</summary>
          <pre>{message}</pre>
        </details>
      </div>
    )
  }
}
