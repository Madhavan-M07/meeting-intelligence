import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useState } from 'react'

import { BackendStatus } from './BackendStatus'

export function App() {
  const [queryClient] = useState(() => new QueryClient())

  return (
    <QueryClientProvider client={queryClient}>
      <header className="app-header">
        <h1 className="app-header__title">Meeting Intelligence</h1>
        <BackendStatus />
      </header>
      <main className="app-main">
        <p>Upload a meeting transcript and ask questions about it. Coming soon.</p>
      </main>
    </QueryClientProvider>
  )
}
