import { describe, expect, it } from 'vitest'

import {
  draftLines,
  renameSpeaker,
  setLineSpeaker,
  speakerNameProblem,
  speakersIn,
} from './transcriptDraft'

const DRAFT = [
  '[00:00:01] Speaker 1: Ship it Friday.',
  '[00:00:09] Speaker 2: QA needs two days: maybe three.',
  'a continuation line',
  '[00:00:15] Speaker 1: See https://example.com',
].join('\n')

describe('speakersIn', () => {
  it('lists each speaker once, in order of first appearance', () => {
    expect(speakersIn(DRAFT)).toEqual(['Speaker 1', 'Speaker 2'])
  })
})

describe('renameSpeaker', () => {
  it('renames only that speaker’s labels, never the spoken text', () => {
    const renamed = renameSpeaker(DRAFT, 'Speaker 2', 'Bob')

    expect(renamed.split('\n')).toEqual([
      '[00:00:01] Speaker 1: Ship it Friday.',
      '[00:00:09] Bob: QA needs two days: maybe three.',
      'a continuation line',
      '[00:00:15] Speaker 1: See https://example.com',
    ])
  })

  it('merges two speakers when given an existing name', () => {
    const merged = renameSpeaker(DRAFT, 'Speaker 2', 'Speaker 1')

    expect(speakersIn(merged)).toEqual(['Speaker 1'])
  })
})

describe('speakerNameProblem', () => {
  it('accepts a normal name', () => {
    expect(speakerNameProblem('Priya Raman')).toBeNull()
  })

  it.each([
    ['', 'Give the speaker a name.'],
    ['Priya: PM', 'cannot contain'],
    ['one two three four five', 'at most 4 words'],
    ['x'.repeat(61), 'at most 60 characters'],
  ])('rejects %j', (name, problem) => {
    expect(speakerNameProblem(name)).toContain(problem)
  })
})

describe('draftLines and setLineSpeaker', () => {
  it('lists the speaker lines with their position, clock, speaker and text', () => {
    expect(draftLines(DRAFT)).toEqual([
      { index: 0, clock: '00:00:01', speaker: 'Speaker 1', text: 'Ship it Friday.' },
      {
        index: 1,
        clock: '00:00:09',
        speaker: 'Speaker 2',
        text: 'QA needs two days: maybe three.',
      },
      { index: 3, clock: '00:00:15', speaker: 'Speaker 1', text: 'See https://example.com' },
    ])
  })

  it('changes the speaker of one line only', () => {
    const changed = setLineSpeaker(DRAFT, 3, 'Priya')

    expect(changed.split('\n')[0]).toBe('[00:00:01] Speaker 1: Ship it Friday.')
    expect(changed.split('\n')[3]).toBe('[00:00:15] Priya: See https://example.com')
  })
})
