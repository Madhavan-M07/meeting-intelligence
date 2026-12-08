/**
 * Checks done in the browser before uploading, so obvious mistakes get an instant message.
 * The backend checks the same rules again (docs/product-spec.md, section 1); it has the final say.
 */

export const ACCEPTED_EXTENSIONS = ['.txt', '.vtt'] as const
export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024
export const MAX_TITLE_LENGTH = 200

/** Returns a message saying what is wrong, or null when the file can be uploaded. */
export function checkFile(file: File): string | null {
  const name = file.name.toLowerCase()
  if (!ACCEPTED_EXTENSIONS.some((extension) => name.endsWith(extension))) {
    return `“${file.name}” is not a .txt or .vtt transcript.`
  }
  if (file.size === 0) {
    return `“${file.name}” is empty.`
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `“${file.name}” is larger than 5 MB.`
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
