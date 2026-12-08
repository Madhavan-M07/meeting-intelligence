import { useQuery } from '@tanstack/react-query'

import { getHealth } from '../api/client'
import './BackendStatus.css'

const POLL_INTERVAL_MS = 15_000

export function BackendStatus() {
  const { isPending, isError } = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => getHealth(signal),
    refetchInterval: POLL_INTERVAL_MS,
    retry: false,
  })

  const state = isPending ? 'checking' : isError ? 'offline' : 'online'
  const label = {
    checking: 'Checking backend…',
    offline: 'Backend offline',
    online: 'Backend online',
  }[state]

  return (
    <span className={`status status--${state}`} role="status">
      <span className="status__dot" aria-hidden="true" />
      {label}
    </span>
  )
}
