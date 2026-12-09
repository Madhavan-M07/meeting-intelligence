import { vi } from 'vitest'

import type { MeetingDetail, MeetingListItem, Utterance } from '../api/client'

type Handler = (url: URL, init: RequestInit | undefined) => Response

/**
 * Replaces `fetch` with a tiny fake backend: the route with exactly the URL's path answers.
 * Unknown paths get 404, so a missing stub shows up as a visible error in the test.
 */
export function stubApi(routes: Record<string, Handler>) {
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost')
    const handler = routes[url.pathname]
    return Promise.resolve(
      handler ? handler(url, init) : new Response('not found', { status: 404 }),
    )
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

export function sseStream(events: { event: string; data: unknown }[]): Response {
  const text = events.map((e) => `event: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`).join('')
  return new Response(text, { headers: { 'content-type': 'text/event-stream' } })
}

export const sampleListItem: MeetingListItem = {
  id: 'm1',
  title: 'Beta launch sync',
  meeting_date: '2026-12-01',
  status: 'ready',
  error: null,
  duration_s: 1800,
  speakers: ['Priya', 'Bob'],
  summary: 'The team agreed to ship the beta on Friday if QA signs off.',
  summary_status: 'ready',
  conversation_count: 1,
  created_at: '2026-12-08T10:00:00Z',
}

export const sampleMeeting: MeetingDetail = {
  id: 'm1',
  title: 'Beta launch sync',
  meeting_date: '2026-12-01',
  source_filename: 'beta.txt',
  status: 'ready',
  error: null,
  duration_s: 1800,
  summary: 'The team agreed to ship the beta on Friday if QA signs off.',
  summary_status: 'ready',
  topics: ['Beta launch date', 'QA capacity'],
  speakers: [
    { name: 'Priya', talk_time_s: 1000, talk_time_pct: 55.6, utterance_count: 10 },
    { name: 'Bob', talk_time_s: 800, talk_time_pct: 44.4, utterance_count: 8 },
  ],
  decision_count: 1,
  open_action_item_count: 1,
  decisions: [
    {
      id: 'd1',
      text: 'Ship the beta on Friday if QA signs off',
      made_by: ['Priya', 'Bob'],
      sources: [{ seq: 0, speaker: 'Priya', start_s: 0 }],
    },
  ],
  action_items: [
    {
      id: 'a1',
      task: 'Finish QA',
      owner: 'Bob',
      due_text: 'two more days',
      status: 'open',
      sources: [{ seq: 1, speaker: 'Bob', start_s: 5 }],
    },
  ],
  created_at: '2026-12-08T10:00:00Z',
}

export const sampleLines: Utterance[] = [
  { seq: 0, speaker: 'Priya', start_s: 0, end_s: 4, text: 'Let us ship the beta on Friday.' },
  { seq: 1, speaker: 'Bob', start_s: 5, end_s: 9, text: 'Agreed, but QA needs two more days.' },
]

/** The routes most pages need, with the sample meeting. */
export function defaultRoutes(): Record<string, Handler> {
  return {
    '/health': () => Response.json({ status: 'ok' }),
    '/api/v1/meetings/m1/utterances': () =>
      Response.json({ items: sampleLines, next_cursor: null }),
    '/api/v1/meetings/m1': () => Response.json(sampleMeeting),
    '/api/v1/meetings': () => Response.json({ items: [sampleListItem], next_cursor: null }),
    '/api/v1/conversations': () => Response.json({ items: [], next_cursor: null }),
  }
}
