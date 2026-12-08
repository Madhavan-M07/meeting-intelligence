import { Link } from 'react-router'

import './pages.css'

export function NotFoundPage() {
  return (
    <div className="page page--centered">
      <h1 className="page__title">Page not found</h1>
      <p className="muted">There is nothing at this address.</p>
      <Link to="/">Back to meetings</Link>
    </div>
  )
}
