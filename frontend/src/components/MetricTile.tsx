import type { ReactNode } from 'react'

import { Icon, type IconName } from './Icon'
import './MetricTile.css'

type MetricTileProps = {
  icon: IconName
  label: string
  value: ReactNode
  /** A line under the value: context or a breakdown. */
  hint?: ReactNode
}

/** One number with its label, for dashboard rows. */
export function MetricTile({ icon, label, value, hint }: MetricTileProps) {
  return (
    <div className="metric">
      <span className="metric__icon">
        <Icon name={icon} />
      </span>
      <div className="metric__body">
        <div className="metric__label muted">{label}</div>
        <div className="metric__value">{value}</div>
        {hint && <div className="metric__hint muted">{hint}</div>}
      </div>
    </div>
  )
}

/** A responsive row of tiles. */
export function MetricRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <section className="metric-row" aria-label={label}>
      {children}
    </section>
  )
}
