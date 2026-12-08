import { describe, expect, it } from 'vitest'

import { MAX_UPLOAD_BYTES, checkFile, titleFromFilename } from './uploadRules'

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
