import { describe, expect, it } from 'vitest'

import {
  MAX_AUDIO_BYTES,
  MAX_UPLOAD_BYTES,
  checkFile,
  dateFromFilename,
  isAudioFile,
  titleFromFilename,
} from './uploadRules'

function fileOf(name: string, bytes: number): File {
  return new File([new Uint8Array(bytes)], name)
}

describe('upload rules', () => {
  it('accepts .txt and .vtt in any case', () => {
    expect(checkFile(fileOf('sync.txt', 10))).toBeNull()
    expect(checkFile(fileOf('SYNC.VTT', 10))).toBeNull()
  })

  it('rejects other types, empty files and files over 5 MB', () => {
    expect(checkFile(fileOf('notes.pdf', 10))).toMatch('not a .txt or .vtt')
    expect(checkFile(fileOf('empty.txt', 0))).toMatch('is empty')
    expect(checkFile(fileOf('big.txt', MAX_UPLOAD_BYTES + 1))).toMatch('larger than 5 MB')
  })

  it('makes a readable title from the file name', () => {
    expect(titleFromFilename('beta-launch_sync.txt')).toBe('beta launch sync')
  })
})

describe('dateFromFilename', () => {
  it('finds a YYYY-MM-DD date anywhere in the name', () => {
    expect(dateFromFilename('2026-12-09-beta-review.txt')).toBe('2026-12-09')
    expect(dateFromFilename('standup_2026-02-28.wav')).toBe('2026-02-28')
  })

  it('returns null when there is no real date', () => {
    expect(dateFromFilename('beta-review.txt')).toBeNull()
    expect(dateFromFilename('2026-02-30-review.txt')).toBeNull()
    expect(dateFromFilename('2026-13-01-review.txt')).toBeNull()
    expect(dateFromFilename('12026-12-09.txt')).toBeNull()
  })
})

describe('checkFile with recordings', () => {
  it('accepts an .mp3, .wav or .m4a recording up to 15 MB', () => {
    expect(checkFile(fileOf('standup.MP3', MAX_UPLOAD_BYTES + 1))).toBeNull()
    expect(isAudioFile(fileOf('a.m4a', 10))).toBe(true)
    expect(isAudioFile(fileOf('a.txt', 10))).toBe(false)
  })

  it('rejects a recording over 15 MB', () => {
    expect(checkFile(fileOf('long.wav', MAX_AUDIO_BYTES + 1))).toMatch('larger than 15 MB')
  })
})
