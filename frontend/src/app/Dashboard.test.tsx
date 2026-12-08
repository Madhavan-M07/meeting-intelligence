import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ConversationDetail, MeetingDetail, MeetingListItem } from '../api/client'
import { defaultRoutes, sampleListItem, sampleMeeting, stubApi } from '../test/fakeApi'
import { AppRoutes } from './AppRoutes'

/** A second meeting, in the state each test needs. */
function planning(changes: Partial<MeetingDetail> = {}): MeetingDetail {
  return {
    ...sampleMeeting,
    id: 'm2',
    title: 'Q1 planning',
    summary: null,
    summary_status: 'pending',
    topics: [],
    ...changes,
  }
}

function listItem(meeting: MeetingDetail, conversations = 0): MeetingListItem {
  const { source_filename, topics, ...rest } = meeting
  void source_filename
  void topics
  return {
    ...rest,
    speakers: meeting.speakers.map((s) => s.name),
    conversation_count: conversations,
  }
}

function routes(m2: MeetingDetail, extra = {}) {
  return {
    ...defaultRoutes(),
    '/api/v1/meetings': () =>
      Response.json({ items: [listItem(m2), sampleListItem], next_cursor: null }),
    '/api/v1/meetings/m2': () => Response.json(m2),
    ...extra,
  }
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function briefing() {
  return screen.findByRole('region', { name: 'Meeting briefing' })
}

function chatPanel() {
  return screen.findByRole('region', { name: 'Chat about this meeting' })
}

describe('Dashboard: one meeting at a time', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows the summary, topics and id of the meeting being talked about', async () => {
    stubApi(routes(planning()))
    renderAt('/?m=m1')

    const panel = await briefing()
    expect(await within(panel).findByText(sampleMeeting.summary ?? '')).toBeVisible()
    expect(within(panel).getByText('QA capacity')).toBeVisible()
    expect(within(panel).getByRole('button', { name: 'Copy meeting ID m1' })).toBeVisible()
    expect(within(panel).getByText('Summary written')).toBeVisible()
  })

  it('switching meeting with the picker changes the briefing and the chat scope', async () => {
    stubApi(routes(planning({ status: 'ready', summary_status: 'ready' })))
    renderAt('/?m=m1')

    await userEvent.click(
      await screen.findByRole('button', { name: 'Change meeting (now: Beta launch sync)' }),
    )
    const dialog = screen.getByRole('dialog', { name: 'Choose a meeting' })
    await userEvent.click(await within(dialog).findByRole('button', { name: /Q1 planning/ }))

    expect(
      await screen.findByRole('button', { name: 'Change meeting (now: Q1 planning)' }),
    ).toBeVisible()
    expect(
      within(await chatPanel()).getByText(/Answers come only from “Q1 planning”/),
    ).toBeVisible()
    expect(sessionStorage.getItem('dashboard:meeting')).toBe('m2')
  })

  it('follows a meeting live: indexing first, chat opens when it is done', async () => {
    stubApi(routes(planning({ status: 'processing' })))
    renderAt('/?m=m2')

    expect(await within(await briefing()).findByText('Indexing for search…')).toBeVisible()
    expect(within(await briefing()).getByText('Starts as soon as indexing is done.')).toBeVisible()
    expect(
      within(await chatPanel()).getByText(/You can chat as soon as indexing finishes/),
    ).toBeVisible()
  })

  it('while the summary is written, the meeting can already be asked about', async () => {
    stubApi(routes(planning({ status: 'ready', summary_status: 'pending' })))
    renderAt('/?m=m2')

    expect(await within(await briefing()).findByText('Writing the summary…')).toBeVisible()
    expect(within(await briefing()).getByText('Indexed for search')).toBeVisible()
    expect(within(await chatPanel()).getByRole('textbox', { name: 'Your question' })).toBeEnabled()
  })

  it('a failed summary can be written again', async () => {
    let meeting = planning({ status: 'ready', summary_status: 'failed' })
    const post = vi.fn(() => {
      meeting = planning({ status: 'ready', summary_status: 'pending' })
      return Response.json(meeting, { status: 202 })
    })
    stubApi({
      ...routes(meeting),
      '/api/v1/meetings/m2': () => Response.json(meeting),
      '/api/v1/meetings/m2/summary': post,
    })
    renderAt('/?m=m2')

    await userEvent.click(
      await within(await briefing()).findByRole('button', { name: /Write summary/ }),
    )

    expect(post).toHaveBeenCalledOnce()
    expect(await within(await briefing()).findByText('Writing the summary…')).toBeVisible()
  })

  it('earlier chats about the meeting can be reopened', async () => {
    const earlier: ConversationDetail = {
      id: 'c9',
      title: 'Who owns QA?',
      scope_meeting_ids: ['m1'],
      message_count: 2,
      created_at: '2026-12-08T10:00:00Z',
      updated_at: '2026-12-08T10:00:00Z',
      messages: [
        {
          role: 'user',
          text: 'Who owns QA?',
          citations: [],
          answered: null,
          created_at: '2026-12-08T10:00:00Z',
        },
        {
          role: 'assistant',
          text: 'Bob owns QA.',
          citations: [],
          answered: true,
          created_at: '2026-12-08T10:00:01Z',
        },
      ],
    }
    const { messages, ...item } = earlier
    void messages
    const listed = vi.fn((url: URL) =>
      Response.json({
        items: url.searchParams.get('meeting_id') === 'm1' ? [item] : [],
        next_cursor: null,
      }),
    )
    stubApi(
      routes(planning(), {
        '/api/v1/conversations': listed,
        '/api/v1/conversations/c9': () => Response.json(earlier),
      }),
    )
    renderAt('/?m=m1')

    await userEvent.click(
      await within(await chatPanel()).findByRole('button', { name: /Earlier chats \(1\)/ }),
    )
    await userEvent.click(screen.getByRole('button', { name: /Who owns QA\?/ }))

    expect(await within(await chatPanel()).findByText('Bob owns QA.')).toBeVisible()
  })

  it('a new upload becomes the meeting being talked about, with its progress', async () => {
    stubApi(
      routes(planning({ status: 'processing' }), {
        '/api/v1/meetings': (_: URL, init: RequestInit | undefined) =>
          init?.method === 'POST'
            ? Response.json(
                {
                  id: 'm2',
                  title: 'Q1 planning',
                  status: 'processing',
                  utterance_count: 18,
                  speakers: ['Priya', 'Bob'],
                  duration_s: 1800,
                },
                { status: 202 },
              )
            : Response.json({ items: [sampleListItem], next_cursor: null }),
      }),
    )
    renderAt('/?m=m1')
    await userEvent.click(await screen.findByRole('button', { name: 'Upload transcript' }))

    const input = document.querySelector<HTMLInputElement>('input[type="file"]')
    if (!input) throw new Error('file input missing')
    await userEvent.upload(input, new File(['[00:00:01] A: hi'], 'q1.txt'), { applyAccept: false })
    await userEvent.click(screen.getByRole('button', { name: /Upload and analyse/ }))

    expect(
      await screen.findByRole('button', { name: 'Change meeting (now: Q1 planning)' }),
    ).toBeVisible()
    expect(await within(await briefing()).findByText('Indexing for search…')).toBeVisible()
  })

  it('with no meetings yet, it starts with the upload', async () => {
    stubApi({
      ...defaultRoutes(),
      '/api/v1/meetings': () => Response.json({ items: [], next_cursor: null }),
    })
    renderAt('/')

    expect(await screen.findByText('Your first meeting starts here')).toBeVisible()
    expect(screen.getByRole('button', { name: /Upload and analyse/ })).toBeVisible()
  })
})

describe('Meetings page', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('lists every meeting with its chats, and Chat opens it on the dashboard', async () => {
    stubApi(routes(planning({ status: 'ready', summary_status: 'ready', summary: 'Plan Q1.' })))
    renderAt('/meetings')

    const list = await screen.findByRole('list', { name: 'Meetings' })
    const [q1, beta] = within(list).getAllByRole('listitem')
    if (!q1 || !beta) throw new Error('expected two meetings')
    expect(within(q1).getByText('No chats yet')).toBeVisible()
    expect(within(q1).getByText('Plan Q1.')).toBeVisible()
    expect(within(beta).getByText('1 chat')).toBeVisible()

    await userEvent.click(within(beta).getByRole('link', { name: 'Chat about Beta launch sync' }))

    expect(
      await screen.findByRole('button', { name: 'Change meeting (now: Beta launch sync)' }),
    ).toBeVisible()
  })
})
