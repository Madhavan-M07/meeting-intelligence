import { Link } from 'react-router'

import type { MeetingListItem } from '../../api/client'
import { AvatarStack } from '../../components/Avatar'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { EmptyState, ErrorState, Skeleton } from '../../components/States'
import { formatDate, formatDuration } from '../../lib/format'
import { StatusBadge } from './StatusBadge'
import { useMeetingList } from './queries'
import './MeetingList.css'

/** All meetings, newest first; `query` filters by title. */
export function MeetingList({ query }: { query: string }) {
  const list = useMeetingList(query)
  const meetings = list.data?.pages.flatMap((page) => page.items) ?? []

  return (
    <Card
      title={query ? `Meetings matching “${query}”` : 'Your meetings'}
      icon="meetings"
      actions={
        list.isSuccess && <span className="muted meeting-list__count">{meetings.length}</span>
      }
    >
      {list.isPending ? (
        <Skeleton lines={5} />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : meetings.length === 0 ? (
        <EmptyState
          icon={query ? 'search' : 'upload'}
          title={query ? 'No matches' : 'No meetings yet'}
        >
          {query ? 'No meeting title contains that text.' : 'Upload a transcript to get started.'}
        </EmptyState>
      ) : (
        <>
          <ul className="meeting-list">
            {meetings.map((meeting) => (
              <MeetingRow key={meeting.id} meeting={meeting} />
            ))}
          </ul>
          {list.hasNextPage && (
            <div className="meeting-list__more">
              <Button onClick={() => void list.fetchNextPage()} disabled={list.isFetchingNextPage}>
                {list.isFetchingNextPage ? 'Loading…' : 'Load more'}
              </Button>
            </div>
          )}
        </>
      )}
    </Card>
  )
}

function MeetingRow({ meeting }: { meeting: MeetingListItem }) {
  return (
    <li>
      <Link to={`/meetings/${meeting.id}`} className="meeting-row">
        <div className="meeting-row__main">
          <span className="meeting-row__title">{meeting.title}</span>
          <span className="meeting-row__meta muted">
            {formatDate(meeting.meeting_date ?? meeting.created_at)} ·{' '}
            {formatDuration(meeting.duration_s)}
          </span>
          {meeting.status === 'failed' && meeting.error && (
            <span className="meeting-row__error">{meeting.error}</span>
          )}
        </div>
        <AvatarStack names={meeting.speakers} />
        <StatusBadge status={meeting.status} />
      </Link>
    </li>
  )
}
