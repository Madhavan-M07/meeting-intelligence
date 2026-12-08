import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ConversationDetail } from '../api/client'
import { defaultRoutes, sseStream, stubApi } from '../test/fakeApi'
import { AppRoutes } from './AppRoutes'

const saved: ConversationDetail = {
  id: 'c1',
  title: 'Who raised QA?',
  scope_meeting_ids: null,
  message_count: 2,
  created_at: '2026-12-08T10:00:00Z',
  updated_at: '2026-12-08T10:00:00Z',
  messages: [
    {
      role: 'user',
      text: 'Who raised QA?',
      citations: [],
      answered: null,
      created_at: '2026-12-08T10:00:00Z',
    },
    {
      role: 'assistant',
      text: 'Bob did [S1].',
      citations: [
        {
          label: 'S1',
          meeting_id: 'm1',
          meeting_title: 'Beta launch sync',
          seq: 1,
          speaker: 'Bob',
          start_s: 5,
          quote: 'Agreed, but QA needs two more days.',
        },
      ],
      answered: true,
      created_at: '2026-12-08T10:00:01Z',
    },
  ],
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

function memoryRoutes(onDelete = vi.fn()) {
  const { messages, ...item } = saved
  void messages
  return {
    ...defaultRoutes(),
    '/api/v1/conversations': () => Response.json({ items: [item], next_cursor: null }),
    '/api/v1/conversations/c1': (_: URL, init: RequestInit | undefined) => {
      if (init?.method === 'DELETE') {
        onDelete()
        return new Response(null, { status: 204 })
      }
      return Response.json(saved)
    },
  }
}

describe('Memory', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('lists saved conversations and shows the selected one with its sources', async () => {
    stubApi(memoryRoutes())
    renderAt('/memory')

    expect(screen.getByRole('heading', { level: 1, name: 'Memory' })).toBeInTheDocument()
    const list = await screen.findByRole('region', { name: 'Saved conversations' })
    expect(await within(list).findByRole('button', { name: /Who raised QA\?/ })).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Bob · 00:00:05' })).toBeInTheDocument()
  })

  it('continues a saved conversation in Ask AI', async () => {
    const fetchMock = stubApi({
      ...memoryRoutes(),
      '/api/v1/chat': () =>
        sseStream([
          {
            event: 'meta',
            data: {
              conversation_id: 'c1',
              route: 'factual_qa',
              filters: { speaker: null },
              standalone_question: 'And who agreed?',
              history_used: 2,
            },
          },
          { event: 'token', data: { text: 'Nobody else.' } },
          { event: 'done', data: { answered: false } },
        ]),
    })
    renderAt('/memory')

    await userEvent.click(await screen.findByRole('button', { name: 'Continue' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Ask AI' })).toBeInTheDocument()
    expect(await screen.findByText('Who raised QA?')).toBeInTheDocument()

    await userEvent.type(screen.getByRole('textbox', { name: 'Your question' }), 'And who?{Enter}')

    expect(await screen.findByText(/Remembered 2 earlier messages/)).toBeInTheDocument()
    const chatCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/chat'))
    const body = JSON.parse(String(chatCall?.[1]?.body)) as Record<string, unknown>
    expect(body).toMatchObject({ question: 'And who?', conversation_id: 'c1' })
  })

  it('asks for confirmation before forgetting a conversation', async () => {
    const onDelete = vi.fn()
    stubApi(memoryRoutes(onDelete))
    renderAt('/memory')

    await userEvent.click(await screen.findByRole('button', { name: 'Forget' }))
    expect(onDelete).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Click again to forget' }))

    expect(onDelete).toHaveBeenCalledOnce()
  })

  it('shows people across meetings in the knowledge tab', async () => {
    stubApi(memoryRoutes())
    renderAt('/memory?tab=knowledge')

    expect(await screen.findByText('Priya')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: 'Beta launch sync' }).length).toBeGreaterThan(0)
  })
})
