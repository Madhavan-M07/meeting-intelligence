import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { stubApi } from '../../test/fakeApi'
import { UploadCard } from './UploadCard'

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <UploadCard />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function chooseFile(name: string) {
  const input = document.querySelector<HTMLInputElement>('input[type="file"]')
  if (!input) throw new Error('file input missing')
  return userEvent.upload(input, new File(['[00:00:01] A: hi'], name), { applyAccept: false })
}

describe('UploadCard', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('rejects a wrong file type before uploading', async () => {
    const fetchMock = stubApi({})
    renderCard()

    await chooseFile('notes.pdf')

    expect(screen.getByRole('alert')).toHaveTextContent('not a .txt or .vtt')
    expect(screen.getByRole('button', { name: /Upload and analyse/ })).toBeDisabled()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('lists the lines the server could not parse', async () => {
    stubApi({
      '/api/v1/meetings': () =>
        Response.json(
          {
            title: 'Transcript format is invalid',
            status: 422,
            errors: [{ line: 14, reason: 'missing timestamp' }],
          },
          { status: 422, headers: { 'content-type': 'application/problem+json' } },
        ),
    })
    renderCard()

    await chooseFile('bad.txt')
    await userEvent.click(screen.getByRole('button', { name: /Upload and analyse/ }))

    expect(await screen.findByText('Transcript format is invalid')).toBeInTheDocument()
    expect(screen.getByText('Line 14')).toBeInTheDocument()
  })

  it('confirms an upload and links to the meeting', async () => {
    stubApi({
      '/api/v1/meetings': () =>
        Response.json(
          {
            id: 'new',
            title: 'Weekly',
            status: 'processing',
            utterance_count: 12,
            speakers: ['A'],
            duration_s: 300,
          },
          { status: 202 },
        ),
    })
    renderCard()

    await chooseFile('weekly.vtt')
    await userEvent.click(screen.getByRole('button', { name: /Upload and analyse/ }))

    expect(await screen.findByRole('link', { name: 'Open' })).toHaveAttribute(
      'href',
      '/meetings/new',
    )
  })
})
