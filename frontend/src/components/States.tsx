import type { ReactNode } from 'react'

import { describeError } from '../lib/errors'
import { Button } from './Button'
import { Icon, type IconName } from './Icon'
import './States.css'

/** A failed request: what went wrong, and a retry button when retrying makes sense. */
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { title, detail } = describeError(error)
  return (
    <div className="state state--error" role="alert">
      <Icon name="alert" size={20} />
      <div className="state__text">
        <strong>{title}</strong>
        {detail && <span className="muted">{detail}</span>}
      </div>
      {onRetry && (
        <Button icon="refresh" onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  )
}

type EmptyStateProps = { icon: IconName; title: string; children?: ReactNode }

export function EmptyState({ icon, title, children }: EmptyStateProps) {
  return (
    <div className="state state--empty">
      <span className="state__icon">
        <Icon name={icon} size={20} />
      </span>
      <strong>{title}</strong>
      {children && <div className="muted">{children}</div>}
    </div>
  )
}

/** Grey placeholder bars while data loads. */
export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div className="skeleton" aria-busy="true" aria-label="Loading">
      {Array.from({ length: lines }, (_, index) => (
        <span key={index} className="skeleton__line" />
      ))}
    </div>
  )
}
