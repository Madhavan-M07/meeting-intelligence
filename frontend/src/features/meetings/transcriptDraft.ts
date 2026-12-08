/**
 * Pure helpers for reviewing a draft transcript made from a recording, before it is uploaded.
 * Lines look like `[00:01:23] Speaker 1: text` (the canonical format, docs/product-spec.md).
 */

/** Same limits as the backend's transcript parser (app/ingestion/parsing.py). */
export const MAX_SPEAKER_NAME_LENGTH = 60
export const MAX_SPEAKER_NAME_WORDS = 4

// `[clock] Speaker:` at the start of a line; the speaker is everything up to the first colon
const SPEAKER_LINE = /^(\s*\[[\d.,:]+\]\s*)([^:\n]+?)(\s*:(?!\/\/))/

/** Speaker labels in order of first appearance. */
export function speakersIn(text: string): string[] {
  const speakers = new Set<string>()
  for (const line of text.split('\n')) {
    const match = SPEAKER_LINE.exec(line)
    if (match?.[2]) speakers.add(match[2].trim())
  }
  return [...speakers]
}

/** Every line spoken by `from` gets the label `to`. Renaming to an existing name merges the two. */
export function renameSpeaker(text: string, from: string, to: string): string {
  return text
    .split('\n')
    .map((line) =>
      line.replace(SPEAKER_LINE, (whole, before: string, speaker: string, colon: string) =>
        speaker.trim() === from ? `${before}${to}${colon}` : whole,
      ),
    )
    .join('\n')
}

/** Why `name` cannot be a speaker label, or null if it can. */
export function speakerNameProblem(name: string): string | null {
  const trimmed = name.trim()
  if (!trimmed) return 'Give the speaker a name.'
  if (/[:[\]]/.test(trimmed)) return 'A name cannot contain “:”, “[” or “]”.'
  if (trimmed.split(/\s+/).length > MAX_SPEAKER_NAME_WORDS) return 'Use at most 4 words.'
  if (trimmed.length > MAX_SPEAKER_NAME_LENGTH) return 'Use at most 60 characters.'
  return null
}

/** The label the local model gives every line: it cannot tell voices apart (ADR 0011). */
export const PLACEHOLDER_SPEAKER = 'Speaker'

export type DraftLine = {
  /** Position in `text.split('\n')`, for `setLineSpeaker`. */
  index: number
  clock: string
  speaker: string
  text: string
}

const CLOCK = /\[([\d.,:]+)\]/

/** The lines that start with `[clock] Speaker:`, in order. */
export function draftLines(text: string): DraftLine[] {
  const lines: DraftLine[] = []
  text.split('\n').forEach((line, index) => {
    const match = SPEAKER_LINE.exec(line)
    if (!match?.[1] || !match[2]) return
    lines.push({
      index,
      clock: CLOCK.exec(match[1])?.[1] ?? '',
      speaker: match[2].trim(),
      text: line.slice(match[0].length).trim(),
    })
  })
  return lines
}

/** The same text with one line's speaker changed. */
export function setLineSpeaker(text: string, index: number, to: string): string {
  return text
    .split('\n')
    .map((line, i) =>
      i === index
        ? line.replace(
            SPEAKER_LINE,
            (_whole, before: string, _speaker: string, colon: string) => `${before}${to}${colon}`,
          )
        : line,
    )
    .join('\n')
}
