import { Link } from 'react-router'

import type { MeetingListItem } from '../../api/client'
import { AvatarStack } from '../../components/Avatar'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { Icon } from '../../components/Icon'
import { EmptyState, ErrorState, Skeleton } from '../../components/States'
import { formatDate, formatDuration, plural } from '../../lib/format'
import { StatusBadge } from './StatusBadge'
import { useMeetingList } from './queries'
import './MeetingList.css'

/** Where "Chat" takes a meeting: the dashboard, talking about that meeting. */
function chatAboutMeetingPath(meetingId: string): string {
  return `/?m=${encodeURIComponent(meetingId)}`
}

/**
 * Every meeting, newest first, page by page; `query` filters by title. Each row says what the
 * meeting is about and how many chats it has, with "Chat" and "Transcript" actions.
 */
export function MeetingList({ query }: { query: string }) {
  const list = useMeetingList(query)
  const meetings = list.data?.pages.flatMap((page) => page.items) ?? []

  return (
    <Card
      title={query ? `Meetings matching “${query}”` : 'All meetings'}
      icon="meetings"
      actions={
        list.isSuccess && (
          <span className="muted meeting-list__count">
            {list.hasNextPage ? `${meetings.length}+` : meetings.length} shown
          </span>
        )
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
          {query ? (
            'No meeting title contains that text.'
          ) : (
            <>
              <Link to="/?upload=1">Upload a transcript</Link> to get started.
            </>
          )}
        </EmptyState>
      ) : (
        <>
          <ul className="meeting-list" aria-label="Meetings">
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
  const chats = meeting.conversation_count
  return (
    <li className="meeting-row">
      <div className="meeting-row__main">
        <Link to={chatAboutMeetingPath(meeting.id)} className="meeting-row__title">
          {meeting.title}
        </Link>
        <span className="meeting-row__meta muted">
          {formatDate(meeting.meeting_date ?? meeting.created_at)} ·{' '}
          {formatDuration(meeting.duration_s)} · {plural(meeting.speakers.length, 'speaker')}
        </span>
        <SummaryPreview meeting={meeting} />
      </div>
      <div className="meeting-row__side">
        <AvatarStack names={meeting.speakers} />
        <span className="meeting-row__chats muted" title="Saved chats about this meeting">
          <Icon name="chat" size={14} />
          {chats === 0 ? 'No chats yet' : plural(chats, 'chat')}
        </span>
        <StatusBadge status={meeting.status} />
      </div>
      <div className="meeting-row__actions">
        <Link
          to={chatAboutMeetingPath(meeting.id)}
          className="button button--primary"
          aria-label={`Chat about ${meeting.title}`}
        >
          <Icon name="chat" size={16} />
          Chat
        </Link>
        <Link
          to={`/meetings/${meeting.id}`}
          className="button button--secondary"
          aria-label={`Open the transcript of ${meeting.title}`}
        >
          <Icon name="file" size={16} />
          Transcript
        </Link>
      </div>
    </li>
  )
}

function SummaryPreview({ meeting }: { meeting: MeetingListItem }) {
  if (meeting.status === 'failed') {
    return <span className="meeting-row__error">{meeting.error ?? 'Processing failed'}</span>
  }
  if (meeting.summary) return <span className="meeting-row__summary">{meeting.summary}</span>
  const pending = meeting.status === 'processing' || meeting.summary_status === 'pending'
  return (
    <span className="meeting-row__summary muted">
      {pending ? 'Summary on its way…' : 'No summary yet'}
    </span>
  )
}
