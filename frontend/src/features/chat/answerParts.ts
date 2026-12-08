import type { Citation } from '../../api/client'

/**
 * An answer's text with its `[S3]` / `[S1, S2]` markers turned into citation chips
 * (docs/api.md, section 5: "How citations work").
 */
export type AnswerPart =
  | { kind: 'text'; text: string }
  | { kind: 'cite'; citations: Citation[] }
  /** A marker whose citations have not arrived yet (still streaming). */
  | { kind: 'pending' }

const MARKER = /\s*\[(S\d+(?:\s*,\s*S\d+)*)\]/g
/** A marker cut off mid-stream, e.g. a trailing `[S1,`: hidden until the rest arrives. */
const PARTIAL_MARKER = /\s*\[(?:S\d*(?:\s*,\s*S?\d*)*)?$/

/**
 * `citations` is null while the answer streams. Once it is known, markers the backend did
 * not validate are dropped, so only real transcript lines become chips.
 */
export function answerParts(text: string, citations: Citation[] | null): AnswerPart[] {
  const source = citations === null ? text.replace(PARTIAL_MARKER, '') : text
  const byLabel = new Map((citations ?? []).map((citation) => [citation.label, citation]))
  const parts: AnswerPart[] = []
  let from = 0

  for (const match of source.matchAll(MARKER)) {
    if (match.index > from) parts.push({ kind: 'text', text: source.slice(from, match.index) })
    from = match.index + match[0].length
    if (citations === null) {
      parts.push({ kind: 'pending' })
      continue
    }
    const cited = (match[1] ?? '')
      .split(',')
      .map((label) => byLabel.get(label.trim()))
      .filter((citation): citation is Citation => citation !== undefined)
    if (cited.length > 0) parts.push({ kind: 'cite', citations: cited })
  }
  if (from < source.length) parts.push({ kind: 'text', text: source.slice(from) })
  return parts
}
