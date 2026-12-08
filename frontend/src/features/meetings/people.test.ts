import { describe, expect, it } from 'vitest'

import { sampleListItem } from '../../test/fakeApi'
import { people } from './queries'

describe('people', () => {
  it('groups speakers across meetings, ignoring case, most meetings first', () => {
    const second = { ...sampleListItem, id: 'm2', title: 'Retro', speakers: ['bob', 'Chen'] }

    const result = people([sampleListItem, second])

    expect(result.map((p) => [p.name, p.meetings.length])).toEqual([
      ['Bob', 2],
      ['Chen', 1],
      ['Priya', 1],
    ])
  })
})
