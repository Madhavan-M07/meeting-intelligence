import { useState } from 'react'

import { Button } from '../components/Button'
import { applyTheme, currentTheme, saveTheme, type Theme } from '../lib/theme'

export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(currentTheme)
  const next: Theme = theme === 'dark' ? 'light' : 'dark'

  function toggle() {
    applyTheme(next)
    saveTheme(next)
    setTheme(next)
  }

  return (
    <Button
      variant="ghost"
      iconOnly
      icon={theme === 'dark' ? 'sun' : 'moon'}
      className="topbar__theme"
      onClick={toggle}
      aria-label={`Switch to ${next} theme`}
      title={`Switch to ${next} theme`}
    />
  )
}
