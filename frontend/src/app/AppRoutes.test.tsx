import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { defaultRoutes, sampleLines, sampleMeeting, sseStream, stubApi } from '../test/fakeApi'
import { AppRoutes } from './AppRoutes'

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

describe('AppRoutes', () => {
  beforeEach(() => {
    stubApi(defaultRoutes())
    localStorage.clear()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('the dashboard talks about the newest meeting: briefing and a chat scoped to it', async () => {
    renderAt('/')

    expect(screen.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeInTheDocument()
    expect(
      await screen.findByRole('button', { name: 'Change meeting (now: Beta launch sync)' }),
    ).toBeVisible()
    const briefing = screen.getByRole('region', { name: 'Meeting briefing' })
    expect(
      await within(briefing).findByRole('link', { name: /Open full transcript/ }),
    ).toHaveAttribute('href', '/meetings/m1')
    const chat = screen.getByRole('region', { name: 'Chat about this meeting' })
    expect(within(chat).getByText(/Answers come only from “Beta launch sync”/)).toBeVisible()
    expect(screen.queryByRole('link', { name: 'Back to meetings' })).not.toBeInTheDocument()
  })

  it('shows not found for unknown addresses', () => {
    renderAt('/nope')

    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  })

  it('searching meetings opens the Meetings page with the query', async () => {
    renderAt('/ask')

    await userEvent.type(screen.getByRole('searchbox', { name: 'Search meetings' }), 'beta{Enter}')

    expect(await screen.findByRole('heading', { name: 'Meetings matching “beta”' })).toBeVisible()
    expect(screen.getByRole('searchbox', { name: 'Find meetings by title' })).toHaveValue('beta')
  })

  it('collapses the sidebar and remembers it', async () => {
    renderAt('/')

    await userEvent.click(screen.getByRole('button', { name: 'Collapse sidebar' }))

    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toHaveAttribute(
      'aria-expanded',
      'false',
    )
    expect(localStorage.getItem('sidebar')).toBe('collapsed')
  })

  it('the theme toggle switches and remembers the theme', async () => {
    document.documentElement.dataset.theme = 'light'
    renderAt('/')

    await userEvent.click(screen.getByRole('button', { name: 'Switch to dark theme' }))

    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem('theme')).toBe('dark')
  })

  it('shows a meeting with its transcript and a back link', async () => {
    renderAt('/meetings/m1')

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Beta launch sync' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to meetings' })).toHaveAttribute(
      'href',
      '/meetings',
    )
    expect(await screen.findByText(sampleLines[1]?.text ?? '')).toBeInTheDocument()
  })

  it('lists stored decisions and action items, each linked to its transcript line', async () => {
    renderAt('/meetings/m1')
    await screen.findByText(sampleLines[1]?.text ?? '')

    const decisions = screen.getByRole('list', { name: 'Decisions' })
    expect(within(decisions).getByText('Ship the beta on Friday if QA signs off')).toBeVisible()
    const items = screen.getByRole('list', { name: 'Action items' })
    expect(within(items).getByText('Finish QA')).toBeVisible()
    expect(within(items).getByText('two more days')).toBeVisible()

    await userEvent.click(
      within(items).getByRole('button', { name: "Show Bob's line at 00:00:05" }),
    )
    expect(document.querySelector('[data-seq="1"]')).toHaveClass('is-active')
  })

  it('says when a meeting does not exist', async () => {
    renderAt('/meetings/missing')

    expect(await screen.findByText('Meeting not found')).toBeInTheDocument()
  })

  it('asks a question, streams the answer and jumps to the cited line', async () => {
    stubApi({
      ...defaultRoutes(),
      '/api/v1/chat': () =>
        sseStream([
          {
            event: 'meta',
            data: {
              conversation_id: 'c1',
              route: 'factual_qa',
              filters: { speaker: null },
              standalone_question: 'Who?',
              history_used: 0,
            },
          },
          { event: 'token', data: { text: 'Bob raised QA capacity [S1].' } },
          {
            event: 'citations',
            data: {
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
            },
          },
          { event: 'done', data: { answered: true } },
        ]),
    })
    renderAt('/meetings/m1')
    await screen.findByText(sampleLines[0]?.text ?? '')

    await userEvent.type(screen.getByRole('textbox', { name: 'Your question' }), 'Who?{Enter}')

    const chip = await screen.findByRole('button', { name: 'Bob · 00:00:05' })
    await userEvent.click(chip)
    const line = document.querySelector('[data-seq="1"]')
    expect(line).toHaveClass('is-active')
  })

  it('deletes a meeting after a second click and returns to the meetings list', async () => {
    const deleted = vi.fn(() => new Response(null, { status: 204 }))
    stubApi({
      ...defaultRoutes(),
      '/api/v1/meetings/m1': (_url, init) =>
        init?.method === 'DELETE' ? deleted() : Response.json(sampleMeeting),
    })
    renderAt('/meetings/m1')

    await userEvent.click(await screen.findByRole('button', { name: 'Delete meeting' }))
    expect(deleted).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Click again to delete' }))

    expect(await screen.findByRole('heading', { level: 1, name: 'Meetings' })).toBeVisible()
    expect(deleted).toHaveBeenCalledTimes(1)
  })
})
