import { Component, type ReactNode } from 'react';

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
}

/**
 * Global error boundary (roadmap 20 polish). Class component because React
 * error boundaries require one — the only class component in the frontend.
 */
export default class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <section data-testid="error-boundary">
          <h1>Something went wrong</h1>
          <p className="error-note" role="alert">
            {this.state.error.message}
          </p>
          <button type="button" onClick={() => window.location.reload()}>
            Reload LongVid
          </button>
        </section>
      );
    }
    return this.props.children;
  }
}
