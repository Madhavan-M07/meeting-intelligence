/** Light / dark theme: the user's saved choice wins, otherwise the operating system's setting. */

export type Theme = 'light' | 'dark'

// Also read by the inline script in index.html, which applies the theme before first paint.
export const THEME_STORAGE_KEY = 'theme'

export function resolveTheme(stored: string | null, prefersDark: boolean): Theme {
  if (stored === 'light' || stored === 'dark') {
    return stored
  }
  return prefersDark ? 'dark' : 'light'
}

export function readStoredTheme(): string | null {
  try {
    return localStorage.getItem(THEME_STORAGE_KEY)
  } catch {
    return null // storage can be blocked (private mode, browser settings)
  }
}

export function saveTheme(theme: Theme): void {
  try {
    localStorage.setItem(THEME_STORAGE_KEY, theme)
  } catch {
    // Not saving is fine: the theme still applies for this visit.
  }
}

export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme
}

export function currentTheme(): Theme {
  const prefersDark = window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? false
  return resolveTheme(readStoredTheme(), prefersDark)
}
