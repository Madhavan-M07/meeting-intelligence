import { Link } from 'react-router'

import { ApiError, type UploadResponse } from '../../api/client'
import { Icon } from '../../components/Icon'
import { ErrorState } from '../../components/States'
import { formatDuration, plural } from '../../lib/format'

/** How many line errors to list before "and N more". */
const SHOWN_LINE_ERRORS = 8

/** A rejected file lists the lines that failed (422 from the parser). Styled by UploadCard.css. */
export function UploadError({ error }: { error: Error }) {
  const lineErrors = error instanceof ApiError ? (error.problem.errors ?? []) : []
  return (
    <div className="upload__error">
      <ErrorState error={error} />
      {lineErrors.length > 0 && (
        <ul className="upload__lines">
          {lineErrors.slice(0, SHOWN_LINE_ERRORS).map((item, index) => (
            <li key={index}>
              {item.line !== undefined && <span className="mono">Line {item.line}</span>}{' '}
              {item.reason}
            </li>
          ))}
          {lineErrors.length > SHOWN_LINE_ERRORS && (
            <li className="muted">and {lineErrors.length - SHOWN_LINE_ERRORS} more</li>
          )}
        </ul>
      )}
    </div>
  )
}

/** The uploaded meeting, with a link to open it. Styled by UploadCard.css. */
export function UploadSuccess({ meeting }: { meeting: UploadResponse }) {
  return (
    <div className="upload__success" role="status">
      <Icon name="check" />
      <div>
        <strong>{meeting.title}</strong> uploaded
        <div className="muted">
          {plural(meeting.utterance_count, 'line')} · {plural(meeting.speakers.length, 'speaker')} ·{' '}
          {formatDuration(meeting.duration_s)}. Analysing now: follow it in the briefing.
        </div>
      </div>
      <Link to={`/meetings/${meeting.id}`} className="upload__open">
        Open
      </Link>
    </div>
  )
}
