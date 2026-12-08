import { describe, expect, it } from 'vitest'

import type { Citation } from '../../api/client'
import { answerParts } from './answerParts'

function citation(label: string, seq: number): Citation {
  return {
    label,
    seq,
    meeting_id: 'm1',
    meeting_title: 'Sync',
    speaker: 'Bob',
    start_s: 60,
    quote: 'QA needs two days.',
  }
}

describe('answerParts', () => {
  it('turns markers into citation chips', () => {
    const s1 = citation('S1', 4)
    expect(answerParts('Bob agreed [S1].', [s1])).toEqual([
      { kind: 'text', text: 'Bob agreed' },
      { kind: 'cite', citations: [s1] },
      { kind: 'text', text: '.' },
    ])
  })

  it('groups a multi-label marker and drops labels without a citation', () => {
    const s2 = citation('S2', 7)
    expect(answerParts('Yes [S1, S2]', [s2])).toEqual([
      { kind: 'text', text: 'Yes' },
      { kind: 'cite', citations: [s2] },
    ])
  })

  it('drops a marker entirely when none of its labels were validated', () => {
    expect(answerParts('Made up [S9].', [])).toEqual([
      { kind: 'text', text: 'Made up' },
      { kind: 'text', text: '.' },
    ])
  })

  it('shows pending markers while streaming and hides a cut-off marker', () => {
    expect(answerParts('Bob agreed [S1] and [S', null)).toEqual([
      { kind: 'text', text: 'Bob agreed' },
      { kind: 'pending' },
      { kind: 'text', text: ' and' },
    ])
  })
})
