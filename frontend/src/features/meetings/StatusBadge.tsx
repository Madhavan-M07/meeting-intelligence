import type { MeetingStatus } from '../../api/client'
import { Badge } from '../../components/Badge'

const LOOK = {
  processing: { tone: 'pending', label: 'Processing…' },
  ready: { tone: 'ok', label: 'Ready' },
  failed: { tone: 'error', label: 'Failed' },
} as const

export function StatusBadge({ status }: { status: MeetingStatus }) {
  const { tone, label } = LOOK[status]
  return <Badge tone={tone}>{label}</Badge>
}
