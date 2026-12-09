import type { ReactNode } from 'react'

import type { MeetingDetail } from '../../api/client'
import { Icon } from '../../components/Icon'
import { formatDate, formatDuration, plural } from '../../lib/format'
import { StatusBadge } from './StatusBadge'
import './MeetingHeader.css'

/** Title, facts and status of one meeting, with a notice while it is processing or if it failed. */
export function MeetingHeader({
  meeting,
  actions,
}: {
  meeting: MeetingDetail
  /** Buttons at the end of the title row, e.g. delete. */
  actions?: ReactNode
}) {
  return (
    <header className="meeting-header">
      <div className="meeting-header__top">
        <h1 className="meeting-header__title">{meeting.title}</h1>
        <StatusBadge status={meeting.status} />
        {actions && <div className="meeting-header__actions">{actions}</div>}
      </div>
      <ul className="meeting-header__facts muted">
        <li>
          <Icon name="calendar" size={16} />
          {formatDate(meeting.meeting_date ?? meeting.created_at)}
        </li>
        <li>
          <Icon name="clock" size={16} />
          {formatDuration(meeting.duration_s)}
        </li>
        <li>
          <Icon name="users" size={16} />
          {plural(meeting.speakers.length, 'participant')}
        </li>
        <li>
          <Icon name="file" size={16} />
          {meeting.source_filename}
        </li>
      </ul>
      {meeting.status === 'processing' && (
        <p className="meeting-header__notice" role="status">
          Indexing this meeting for questions. The transcript is readable now; Ask unlocks when it
          is ready.
        </p>
      )}
      {meeting.status === 'failed' && (
        <p className="meeting-header__notice meeting-header__notice--error" role="alert">
          Processing failed{meeting.error ? `: ${meeting.error}` : '.'} Try uploading the file
          again.
        </p>
      )}
    </header>
  )
}
