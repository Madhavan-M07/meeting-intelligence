import { type KeyboardEvent, useId } from 'react'

import { Icon, type IconName } from './Icon'
import './Tabs.css'

export type TabItem<Key extends string> = { key: Key; label: string; icon?: IconName }

type TabsProps<Key extends string> = {
  label: string
  tabs: TabItem<Key>[]
  active: Key
  onChange: (key: Key) => void
}

/** An accessible tab bar (arrow keys move between tabs). Pair with `tabPanelProps`. */
export function Tabs<Key extends string>({ label, tabs, active, onChange }: TabsProps<Key>) {
  const id = useId()

  function onKeyDown(event: KeyboardEvent) {
    const step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0
    if (!step) return
    const index = tabs.findIndex((tab) => tab.key === active)
    const next = tabs[(index + step + tabs.length) % tabs.length]
    if (next) onChange(next.key)
  }

  return (
    <div role="tablist" aria-label={label} className="tabs" onKeyDown={onKeyDown}>
      {tabs.map((tab) => (
        <button
          key={tab.key}
          type="button"
          role="tab"
          id={`${id}-${tab.key}`}
          aria-selected={tab.key === active}
          tabIndex={tab.key === active ? 0 : -1}
          className="tabs__tab"
          onClick={() => onChange(tab.key)}
        >
          {tab.icon && <Icon name={tab.icon} size={16} />}
          {tab.label}
        </button>
      ))}
    </div>
  )
}
