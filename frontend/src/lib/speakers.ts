/**
 * Each speaker gets one of a few muted tones, so the same person looks the same in the
 * transcript, the speakers card and the citation chips. The tones are CSS variables
 * (`--speaker-0` … in index.css), so they follow the light / dark theme.
 */

export const SPEAKER_TONE_COUNT = 6

/** Same name → same tone, on every page. */
export function speakerTone(name: string): number {
  let hash = 0
  for (const char of name.trim().toLowerCase()) {
    hash = (hash * 31 + char.charCodeAt(0)) >>> 0
  }
  return hash % SPEAKER_TONE_COUNT
}

export function speakerColor(name: string): string {
  return `var(--speaker-${speakerTone(name)})`
}
