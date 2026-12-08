import { MetricRow, MetricTile } from '../../components/MetricTile'
import { formatDuration } from '../../lib/format'
import { useMeetingStats } from './queries'

/** Dashboard numbers across the workspace, computed from the meeting list (no extra API). */
export function StatTiles() {
  const stats = useMeetingStats()
  const data = stats.data
  const dash = stats.isPending ? '…' : '—'

  return (
    <MetricRow label="Workspace statistics">
      <MetricTile
        icon="meetings"
        label="Meetings"
        value={data ? `${data.total}${data.more ? '+' : ''}` : dash}
        hint={data && data.failed > 0 ? `${data.failed} failed` : undefined}
      />
      <MetricTile
        icon="chat"
        label="Ready to ask"
        value={data ? data.ready : dash}
        hint={data && data.processing > 0 ? `${data.processing} processing` : undefined}
      />
      <MetricTile
        icon="clock"
        label="Time analysed"
        value={data ? formatDuration(data.totalSeconds) : dash}
      />
      <MetricTile icon="users" label="Speakers" value={data ? data.speakers : dash} />
    </MetricRow>
  )
}
