import type { ReactNode } from 'react'

import './Badge.css'

type BadgeProps = {
  tone?: 'neutral' | 'ok' | 'pending' | 'error'
  children: ReactNode
}

/** A small label; status tones add a coloured dot (the only colour in the UI). */
export function Badge({ tone = 'neutral', children }: BadgeProps) {
  return (
    <span className={`badge badge--${tone}`}>
      {tone !== 'neutral' && <span className="badge__dot" aria-hidden="true" />}
      {children}
    </span>
  )
}
