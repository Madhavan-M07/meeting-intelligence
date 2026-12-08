import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation, useNavigate } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ConversationDetail } from '../api/client'
import { defaultRoutes, sseStream, stubApi } from '../test/fakeApi'
import { AppRoutes } from './AppRoutes'

const QUESTION = 'When do we ship?'
const ANSWER = 'On Friday, if QA agrees.'

/** What the server has saved after one exchange. */
const saved: ConversationDetail = {
  id: 'c1',
  title: QUESTION,
  scope_meeting_ids: null,
  message_count: 2,
  created_at: '2026-12-08T10:00:00Z',
  updated_at: '2026-12-08T10:00:00Z',
  messages: [
    {
      role: 'user',
      text: QUESTION,
      citations: [],
      answered: null,
      created_at: '2026-12-08T10:00:00Z',
    },
    {
      role: 'assistant',
      text: ANSWER,
      citations: [],
      answered: false,
      created_at: '2026-12-08T10:00:01Z',
    },
  ],
}

/** The chat endpoint answers with `ids` in turn; c1 and every id can be fetched as saved. */
function chatRoutes(ids = ['c1']) {
  let call = 0
  const routes: Record<string, () => Response> = {
    '/api/v1/chat': () =>
      sseStream([
        {
          event: 'meta',
          data: {
            conversation_id: ids[Math.min(call++, ids.length - 1)],
            route: 'factual_qa',
            filters: { speaker: null },
            standalone_question: QUESTION,
            history_used: 0,
          },
        },
        { event: 'token', data: { text: ANSWER } },
        { event: 'done', data: { answered: false } },
      ]),
  }
  for (const id of new Set(['c1', ...ids])) {
    routes[`/api/v1/conversations/${id}`] = () => Response.json({ ...saved, id })
  }
  return { ...defaultRoutes(), ...routes }
}

/** Shows the current address, and goes back like the browser's Back button. */
function RouterProbe() {
  const location = useLocation()
  const navigate = useNavigate()
  return (
    <>
      <output aria-label="Address">{location.pathname + location.search}</output>
      <button type="button" onClick={() => void navigate(-1)}>
        Browser back
      </button>
    </>
  )
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
        <RouterProbe />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

async function goTo(label: string) {
  const nav = screen.getByRole('navigation', { name: 'Main' })
  await userEvent.click(within(nav).getByRole('link', { name: label }))
}

/** The URL is updated right after the chat re-renders, so wait for it. */
async function expectAddress(expected: string) {
  await vi.waitFor(() =>
    expect(screen.getByRole('status', { name: 'Address' }).textContent).toBe(expected),
  )
}

async function askOnAskPage() {
  await userEvent.type(
    await screen.findByRole('textbox', { name: 'Your question' }),
    `${QUESTION}{Enter}`,
  )
  await screen.findByRole('link', { name: 'Saved' })
}

describe('remembered chats', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('reopens the conversation after switching pages', async () => {
    stubApi(chatRoutes())
    renderAt('/ask')
    await askOnAskPage()

    await goTo('Dashboard')
    expect(screen.queryByText(ANSWER)).not.toBeInTheDocument()
    await goTo('Ask AI')

    expect(await screen.findByText(ANSWER)).toBeInTheDocument()
    expect(screen.getByText(QUESTION)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Saved' })).toHaveAttribute('href', '/memory?c=c1')
  })

  it('New chat forgets it, so coming back starts empty', async () => {
    stubApi(chatRoutes())
    renderAt('/ask')
    await askOnAskPage()

    await userEvent.click(screen.getByRole('button', { name: 'New chat' }))
    await goTo('Dashboard')
    await goTo('Ask AI')

    expect(await screen.findByRole('button', { name: /What decisions were made/ })).toBeVisible()
    expect(screen.queryByText(ANSWER)).not.toBeInTheDocument()
    expect(sessionStorage.getItem('chat:ask')).toBeNull()
  })

  it('puts the open conversation in the URL, so refresh and bookmarks reopen it', async () => {
    stubApi(chatRoutes())
    renderAt('/ask')
    await askOnAskPage()

    await expectAddress('/ask?c=c1')
  })

  it('New chat clears the URL, and Back returns to the previous conversation', async () => {
    stubApi(chatRoutes(['c2'])) // c1 is already saved; the new chat becomes c2
    renderAt('/ask?c=c1')
    expect(await screen.findByText(ANSWER)).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'New chat' }))
    await expectAddress('/ask')
    await askOnAskPage()
    await expectAddress('/ask?c=c2')

    await userEvent.click(screen.getByRole('button', { name: 'Browser back' }))
    await expectAddress('/ask?c=c1')
    const saved = await screen.findByRole('link', { name: 'Saved' })
    await vi.waitFor(() => expect(saved).toHaveAttribute('href', '/memory?c=c1'))
  })

  it('a meeting reopens its own chat, not the Ask AI one', async () => {
    stubApi(chatRoutes())
    sessionStorage.setItem('chat:meeting:m1', 'c1')
    renderAt('/meetings/m1')

    const chat = await screen.findByRole('region', { name: 'Ask about this meeting' })
    expect(await within(chat).findByText(ANSWER)).toBeInTheDocument()
  })

  it('forgets a conversation that was deleted', async () => {
    stubApi(defaultRoutes()) // GET /api/v1/conversations/gone → 404
    sessionStorage.setItem('chat:ask', 'gone')
    renderAt('/ask')

    expect(await screen.findByRole('button', { name: /What decisions were made/ })).toBeVisible()
    expect(sessionStorage.getItem('chat:ask')).toBeNull()
  })
})
