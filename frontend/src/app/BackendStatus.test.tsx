import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { BackendStatus } from './BackendStatus'

function renderWithQueryClient() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <BackendStatus />
    </QueryClientProvider>,
  )
}

describe('BackendStatus', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows online when /health responds ok', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ status: 'ok' }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
      ),
    )

    renderWithQueryClient()

    expect(await screen.findByText('Backend online')).toBeInTheDocument()
  })

  it('shows offline when /health fails', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('down', { status: 503 })))

    renderWithQueryClient()

    expect(await screen.findByText('Backend offline')).toBeInTheDocument()
  })
})
