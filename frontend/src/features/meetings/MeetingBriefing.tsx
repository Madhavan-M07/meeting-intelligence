import { type ReactNode, useEffect, useState } from 'react'
import { Link } from 'react-router'

import { ApiError, type MeetingDetail } from '../../api/client'
import { AvatarStack } from '../../components/Avatar'
import { Button } from '../../components/Button'
import { Icon, type IconName } from '../../components/Icon'
import { EmptyState, ErrorState, Skeleton } from '../../components/States'
import { formatDate, formatDuration, plural } from '../../lib/format'
import { useMeeting, useWriteSummary } from './queries'
import './MeetingBriefing.css'

/** A meeting at a glance, live: how far processing has got, then its summary and topics.
 * Which meeting it is shows in the "Talking about" bar above it. */
export function MeetingBriefing({ meetingId }: { meetingId: string | null }) {
  return (
    <section className="briefing" aria-label="Meeting briefing">
      <header className="briefing__header">
        <span className="briefing__badge">
          <Icon name="sparkle" size={16} />
        </span>
        <h2 className="briefing__title">AI briefing</h2>
      </header>
      {meetingId ? (
        <BriefingBody key={meetingId} meetingId={meetingId} />
      ) : (
        <EmptyState icon="upload" title="Upload a transcript to start">
          Its briefing appears here as it is analysed: indexing, then a short summary and the key
          topics.
        </EmptyState>
      )}
    </section>
  )
}

function BriefingBody({ meetingId }: { meetingId: string }) {
  const meeting = useMeeting(meetingId)

  if (meeting.isPending) return <Skeleton lines={6} />
  if (meeting.isError) {
    const missing = meeting.error instanceof ApiError && meeting.error.problem.status === 404
    return missing ? (
      <EmptyState icon="search" title="Meeting not found">
        It may have been removed. Pick another meeting from the list.
      </EmptyState>
    ) : (
      <ErrorState error={meeting.error} onRetry={() => void meeting.refetch()} />
    )
  }

  const data = meeting.data
  const lines = data.speakers.reduce((sum, speaker) => sum + speaker.utterance_count, 0)
  return (
    <div className="briefing__body">
      <div className="briefing__meeting">
        <p className="briefing__meta muted">
          {formatDate(data.meeting_date ?? data.created_at)} · {formatDuration(data.duration_s)} ·{' '}
          {plural(lines, 'line')}
        </p>
        <MeetingIdChip id={data.id} />
      </div>

      <Progress meeting={data} lines={lines} />

      {data.summary && (
        <div className="briefing__section">
          <h4 className="briefing__label">Summary</h4>
          <p className="briefing__summary">{data.summary}</p>
        </div>
      )}

      {data.topics.length > 0 && (
        <div className="briefing__section">
          <h4 className="briefing__label">Key topics</h4>
          <ul className="briefing__topics">
            {data.topics.map((topic) => (
              <li key={topic}>{topic}</li>
            ))}
          </ul>
        </div>
      )}

      {data.speakers.length > 0 && (
        <div className="briefing__section">
          <h4 className="briefing__label">Speakers</h4>
          <div className="briefing__speakers">
            <AvatarStack names={data.speakers.map((speaker) => speaker.name)} />
            <span className="muted">
              {data.speakers
                .map((speaker) => `${speaker.name} ${Math.round(speaker.talk_time_pct)}%`)
                .join(' · ')}
            </span>
          </div>
        </div>
      )}

      <div className="briefing__actions">
        <Link to={`/meetings/${data.id}`} className="button button--secondary">
          <Icon name="file" size={16} />
          Open full transcript
        </Link>
      </div>
    </div>
  )
}

type StepState = 'done' | 'active' | 'waiting' | 'failed'

const STEP_ICON: Record<StepState, IconName | null> = {
  done: 'check',
  active: null, // a spinner
  waiting: null, // an empty circle
  failed: 'alert',
}

/** The pipeline as a live checklist: stored → indexed → summary. */
function Progress({ meeting, lines }: { meeting: MeetingDetail; lines: number }) {
  const writeSummary = useWriteSummary(meeting.id)
  const indexing: StepState =
    meeting.status === 'ready' ? 'done' : meeting.status === 'failed' ? 'failed' : 'active'
  const summary: StepState =
    meeting.status !== 'ready'
      ? 'waiting'
      : meeting.summary_status === 'ready'
        ? 'done'
        : meeting.summary_status === 'failed'
          ? 'failed'
          : 'active'

  return (
    <ol className="steps" aria-label="Analysis progress">
      <Step state="done" title="Transcript checked and stored">
        {plural(lines, 'line')} from {plural(meeting.speakers.length, 'speaker')}.
      </Step>
      <Step
        state={indexing}
        title={
          indexing === 'done'
            ? 'Indexed for search'
            : indexing === 'failed'
              ? 'Indexing failed'
              : 'Indexing for search…'
        }
      >
        {indexing === 'done' && 'Ready: questions are answered with cited lines.'}
        {indexing === 'active' && <Elapsed hint="Usually a few seconds." />}
        {indexing === 'failed' && (meeting.error ?? 'Try uploading the file again.')}
      </Step>
      {meeting.status !== 'failed' && (
        <Step
          state={summary}
          title={
            summary === 'done'
              ? 'Summary written'
              : summary === 'failed'
                ? 'No summary yet'
                : summary === 'active'
                  ? 'Writing the summary…'
                  : 'Summary'
          }
        >
          {summary === 'waiting' && 'Starts as soon as indexing is done.'}
          {summary === 'active' && (
            <Elapsed hint="Up to a minute on the local model. You can already chat about it." />
          )}
          {summary === 'failed' && (
            <>
              <span>The AI model was busy or unavailable. </span>
              <Button
                variant="ghost"
                icon="refresh"
                onClick={() => writeSummary.mutate()}
                disabled={writeSummary.isPending}
              >
                {writeSummary.isPending ? 'Starting…' : 'Write summary'}
              </Button>
              {writeSummary.isError && <ErrorState error={writeSummary.error} />}
            </>
          )}
        </Step>
      )}
    </ol>
  )
}

function Step({
  state,
  title,
  children,
}: {
  state: StepState
  title: string
  children?: ReactNode
}) {
  const icon = STEP_ICON[state]
  return (
    <li className={`step step--${state}`} aria-current={state === 'active' ? 'step' : undefined}>
      <span className="step__marker" aria-hidden="true">
        {icon ? <Icon name={icon} size={14} /> : null}
      </span>
      <div className="step__body">
        <span className="step__title">{title}</span>
        {children && <span className="step__detail muted">{children}</span>}
      </div>
    </li>
  )
}

/** Seconds since this step started (since it appeared on screen), ticking live. */
function Elapsed({ hint }: { hint: string }) {
  const [start] = useState(() => Date.now())
  const [now, setNow] = useState(start)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  const seconds = Math.round((now - start) / 1000)
  return (
    <>
      <span className="mono">{seconds}s</span> · {hint}
    </>
  )
}

/** The meeting's id, short, with a button to copy the full id. */
function MeetingIdChip({ id }: { id: string }) {
  const [copied, setCopied] = useState(false)

  function copy() {
    void navigator.clipboard?.writeText(id).then(() => setCopied(true))
  }

  return (
    <button
      type="button"
      className="briefing__id mono"
      title={`Meeting ID ${id} (click to copy)`}
      aria-label={copied ? 'Meeting ID copied' : `Copy meeting ID ${id}`}
      onClick={copy}
    >
      ID {id.slice(0, 8)}
      <Icon name={copied ? 'check' : 'file'} size={12} />
    </button>
  )
}
