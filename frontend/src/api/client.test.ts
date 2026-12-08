import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  ApiError,
  askQuestion,
  listMeetings,
  listUtterances,
  uploadMeeting,
  type ChatEvent,
} from './client'

function stubFetch(response: Response) {
  const fetchMock = vi.fn().mockResolvedValue(response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function sseResponse(chunks: string[]): Response {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
  return new Response(body, { headers: { 'content-type': 'text/event-stream' } })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('api client', () => {
  it('builds the query string and leaves out empty values', async () => {
    const fetchMock = stubFetch(Response.json({ items: [], next_cursor: null }))
    await listMeetings({ q: 'pricing', cursor: null, limit: 20 })
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/v1/meetings?q=pricing&limit=20')
  })

  it('maps camelCase inputs to the API parameter names', async () => {
    const fetchMock = stubFetch(Response.json({ items: [], next_cursor: null }))
    await listUtterances('m 1', { fromSeq: 40, q: 'sso' })
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/v1/meetings/m%201/utterances?from_seq=40&q=sso')
  })

  it('uploads as multipart without setting Content-Type itself', async () => {
    const fetchMock = stubFetch(Response.json({ id: '1' }, { status: 202 }))
    await uploadMeeting({ file: new File(['x'], 'a.txt'), title: '  Sync  ' })
    const init = fetchMock.mock.calls[0]?.[1] as RequestInit
    const form = init.body as FormData
    expect(init.method).toBe('POST')
    expect(form.get('title')).toBe('Sync')
    expect(init.headers).not.toHaveProperty('Content-Type')
  })

  it('turns a problem response into an ApiError', async () => {
    stubFetch(
      Response.json(
        { title: 'Invalid transcript', status: 422, errors: [{ line: 3, reason: 'no timestamp' }] },
        { status: 422, headers: { 'content-type': 'application/problem+json' } },
      ),
    )
    const error = await uploadMeeting({ file: new File(['x'], 'a.txt') }).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).problem.errors?.[0]?.line).toBe(3)
  })

  it('streams chat events in order', async () => {
    const fetchMock = stubFetch(
      sseResponse([
        'event: meta\ndata: {"conversation_id":"c1","route":"factual_qa","filters":{"speaker":null},"standalone_question":"Who?","history_used":0}\n\n',
        'event: token\ndata: {"text":"Marco "}\n\nevent: tok',
        'en\ndata: {"text":"[S1]"}\n\n',
        'event: done\ndata: {"answered":true}\n\n',
      ]),
    )
    const events: ChatEvent[] = []
    for await (const event of askQuestion({ question: 'Who?' })) events.push(event)

    expect(events.map((e) => e.type)).toEqual(['meta', 'token', 'token', 'done'])
    expect(events[2]).toEqual({ type: 'token', text: '[S1]' })
    const init = fetchMock.mock.calls[0]?.[1] as RequestInit
    expect(init.body).toBe('{"question":"Who?"}')
  })

  it('yields an error event when the stream fails part-way', async () => {
    stubFetch(sseResponse(['event: error\ndata: {"title":"Model unavailable","status":503}\n\n']))
    const events: ChatEvent[] = []
    for await (const event of askQuestion({ question: 'Who?' })) events.push(event)
    expect(events).toEqual([
      { type: 'error', problem: { title: 'Model unavailable', status: 503 } },
    ])
  })
})
