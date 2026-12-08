import { Component, type ErrorInfo, type ReactNode } from 'react'

import { Button } from './Button'
import { ErrorState } from './States'

type Props = { children: ReactNode }
type State = { error: unknown }

/** Catches a crash while rendering a page, so the rest of the app (sidebar, nav) keeps working. */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: unknown): State {
    return { error }
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error('Page crashed', error, info.componentStack)
  }

  render() {
    if (this.state.error === null) return this.props.children
    return (
      <div className="page">
        <ErrorState error={this.state.error} />
        <div>
          <Button icon="refresh" onClick={() => this.setState({ error: null })}>
            Try again
          </Button>
        </div>
      </div>
    )
  }
}
