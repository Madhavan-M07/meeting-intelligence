/**
 * Checks done in the browser before uploading, so obvious mistakes get an instant message.
 * The backend checks the same rules again (docs/product-spec.md, section 1); it has the final say.
 */

export const TRANSCRIPT_EXTENSIONS = ['.txt', '.vtt'] as const
/** Recordings are turned into a draft transcript first (docs/api.md, section 9). */
export const AUDIO_EXTENSIONS = ['.mp3', '.wav', '.m4a'] as const
export const ACCEPTED_EXTENSIONS = [...TRANSCRIPT_EXTENSIONS, ...AUDIO_EXTENSIONS]
export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024
/** Backend MAX_AUDIO_BYTES (ADR 0011). */
export const MAX_AUDIO_BYTES = 15 * 1024 * 1024
export const MAX_TITLE_LENGTH = 200

const MEGABYTE = 1024 * 1024

export function isAudioFile(file: File): boolean {
  return hasExtension(file, AUDIO_EXTENSIONS)
}

/** Returns a message saying what is wrong, or null when the file can be uploaded. */
export function checkFile(file: File): string | null {
  const audio = isAudioFile(file)
  if (!audio && !hasExtension(file, TRANSCRIPT_EXTENSIONS)) {
    return `“${file.name}” is not a .txt or .vtt transcript, or an .mp3, .wav or .m4a recording.`
  }
  if (file.size === 0) {
    return `“${file.name}” is empty.`
  }
  const limit = audio ? MAX_AUDIO_BYTES : MAX_UPLOAD_BYTES
  if (file.size > limit) {
    return `“${file.name}” is larger than ${limit / MEGABYTE} MB.`
  }
  return null
}

/** `beta-launch_sync.txt` → `beta launch sync`: a readable default title. */
export function titleFromFilename(filename: string): string {
  return filename
    .replace(/\.[^.]+$/, '')
    .replace(/[-_]+/g, ' ')
    .trim()
}

const ISO_DATE_IN_NAME = /(?:^|\D)(\d{4})-(\d{2})-(\d{2})(?!\d)/

/**
 * `2026-12-09-beta-review.txt` → `2026-12-09`: a suggested meeting date, or null when the name holds
 * no real YYYY-MM-DD date (2026-02-30 is not one).
 */
export function dateFromFilename(filename: string): string | null {
  const match = ISO_DATE_IN_NAME.exec(filename)
  if (!match) return null
  const [, year = '', month = '', day = ''] = match
  const iso = `${year}-${month}-${day}`
  const parsed = new Date(`${iso}T00:00:00Z`)
  // Date rolls 2026-02-30 over to March, so a real date reads back unchanged
  const real = !Number.isNaN(parsed.getTime()) && parsed.toISOString().startsWith(iso)
  return real ? iso : null
}

function hasExtension(file: File, extensions: readonly string[]): boolean {
  const name = file.name.toLowerCase()
  return extensions.some((extension) => name.endsWith(extension))
}
