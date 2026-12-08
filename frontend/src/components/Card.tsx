import type { ReactNode } from 'react'

import { Icon, type IconName } from './Icon'
import './Card.css'

type CardProps = {
  title?: string
  icon?: IconName
  /** Right side of the header, e.g. a filter or a count. */
  actions?: ReactNode
  className?: string
  children: ReactNode
}

export function Card({ title, icon, actions, className, children }: CardProps) {
  return (
    <section className={['card', className].filter(Boolean).join(' ')}>
      {(title || actions) && (
        <header className="card__header">
          {title && (
            <h2 className="card__title">
              {icon && (
                <span className="card__icon">
                  <Icon name={icon} />
                </span>
              )}
              {title}
            </h2>
          )}
          {actions}
        </header>
      )}
      <div className="card__body">{children}</div>
    </section>
  )
}
