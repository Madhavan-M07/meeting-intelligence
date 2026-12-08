import { describe, expect, it } from 'vitest'

import { formatClock, formatDate, formatDuration, formatRelative, initials, plural } from './format'

describe('format', () => {
  it('formats transcript positions as HH:MM:SS', () => {
    expect(formatClock(0)).toBe('00:00:00')
    expect(formatClock(95.7)).toBe('00:01:35')
    expect(formatClock(3725)).toBe('01:02:05')
  })

  it('formats durations for people', () => {
    expect(formatDuration(null)).toBe('—')
    expect(formatDuration(42)).toBe('42 s')
    expect(formatDuration(720)).toBe('12 min')
    expect(formatDuration(3900)).toBe('1 h 05 min')
  })

  it('formats dates without a time-zone shift', () => {
    expect(formatDate('2026-12-01')).toBe('Dec 1, 2026')
    expect(formatDate(null)).toBe('—')
  })

  it('makes plurals and initials', () => {
    expect(plural(1, 'speaker')).toBe('1 speaker')
    expect(plural(3, 'speaker')).toBe('3 speakers')
    expect(initials('Priya Nair')).toBe('PN')
    expect(initials('bob')).toBe('B')
  })

  it('formats times relative to now', () => {
    const now = new Date('2026-12-08T12:00:00Z')
    expect(formatRelative('2026-12-08T11:59:30Z', now)).toBe('just now')
    expect(formatRelative('2026-12-08T11:45:00Z', now)).toBe('15 min ago')
    expect(formatRelative('2026-12-08T09:00:00Z', now)).toBe('3 h ago')
    expect(formatRelative('2026-12-07T10:00:00Z', now)).toBe('yesterday')
    expect(formatRelative('2026-12-01T10:00:00Z', now)).toBe('Dec 1, 2026')
  })
})
