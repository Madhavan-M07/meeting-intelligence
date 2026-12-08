import { describe, expect, it } from 'vitest'

import { createSseParser } from './sse'

describe('createSseParser', () => {
  it('parses named events', () => {
    const parse = createSseParser()
    expect(parse('event: token\ndata: {"text":"Hi"}\n\n')).toEqual([
      { event: 'token', data: '{"text":"Hi"}' },
    ])
  })

  it('waits for the rest of a message split across chunks', () => {
    const parse = createSseParser()
    expect(parse('event: done\nda')).toEqual([])
    expect(parse('ta: {"answered":true}\n\n')).toEqual([
      { event: 'done', data: '{"answered":true}' },
    ])
  })

  it('returns several messages from one chunk and handles CRLF', () => {
    const parse = createSseParser()
    expect(parse('event: a\r\ndata: 1\r\n\r\nevent: b\ndata: 2\n\n')).toEqual([
      { event: 'a', data: '1' },
      { event: 'b', data: '2' },
    ])
  })

  it('joins multi-line data, defaults the event name and skips comments', () => {
    const parse = createSseParser()
    expect(parse(': ping\n\ndata: line 1\ndata: line 2\n\n')).toEqual([
      { event: 'message', data: 'line 1\nline 2' },
    ])
  })
})
