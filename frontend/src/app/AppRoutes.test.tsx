import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { defaultRoutes, sampleLines, sseStream, stubApi } from '../test/fakeApi'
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

  it('shows the dashboard with stats and the meeting list at /', async () => {
    renderAt('/')

    expect(screen.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeInTheDocument()
    const list = await screen.findByRole('list', { name: '' })
    expect(within(list).getByRole('link', { name: /Beta launch sync/ })).toHaveAttribute(
      'href',
      '/meetings/m1',
    )
    expect(screen.queryByRole('link', { name: 'Back to meetings' })).not.toBeInTheDocument()
  })

  it('shows not found for unknown addresses', () => {
    renderAt('/nope')

    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  })

  it('searching meetings puts the query in the URL and the list title', async () => {
    renderAt('/ask')

    await userEvent.type(screen.getByRole('searchbox', { name: 'Search meetings' }), 'beta{Enter}')

    expect(await screen.findByRole('heading', { name: 'Meetings matching “beta”' })).toBeVisible()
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
    expect(screen.getByRole('link', { name: 'Back to meetings' })).toHaveAttribute('href', '/')
    expect(await screen.findByText(sampleLines[1]?.text ?? '')).toBeInTheDocument()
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
})
