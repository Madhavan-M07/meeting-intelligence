import { Link, useNavigate, useParams, useSearchParams } from 'react-router'

import { ApiError, type Citation } from '../../api/client'
import { EmptyState, ErrorState, Skeleton } from '../../components/States'
import { ChatPanel } from '../../features/chat/ChatPanel'
import { EarlierChats } from '../../features/chat/EarlierChats'
import { useChat } from '../../features/chat/useChat'
import { DeleteMeetingButton } from '../../features/meetings/DeleteMeetingButton'
import { MeetingHeader } from '../../features/meetings/MeetingHeader'
import { useMeeting } from '../../features/meetings/queries'
import { OverviewCards } from '../../features/outcomes/OverviewCards'
import { OUTCOME_QUESTIONS } from '../../features/outcomes/questions'
import { TranscriptView } from '../../features/transcript/TranscriptView'
import './pages.css'

export function MeetingPage() {
  const { meetingId = '' } = useParams()
  // Each meeting gets its own view, and its own remembered chat.
  return <MeetingView key={meetingId} meetingId={meetingId} />
}

/** One meeting: header, overview cards, transcript, and an Ask panel scoped to it. */
function MeetingView({ meetingId }: { meetingId: string }) {
  const meeting = useMeeting(meetingId)
  const chat = useChat({ meetingIds: [meetingId], rememberAs: `meeting:${meetingId}` })
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const line = params.get('line')
  const activeSeq = line !== null && /^\d+$/.test(line) ? Number(line) : null

  /** The selected line lives in the URL (`?line=42`), so a cited line can be linked to. */
  function selectLine(seq: number) {
    setParams({ line: String(seq) }, { replace: true })
  }

  function openCitation(citation: Citation) {
    if (citation.meeting_id === meetingId) selectLine(citation.seq)
    else navigate(`/meetings/${citation.meeting_id}?line=${citation.seq}`)
  }

  if (meeting.isPending) {
    return (
      <div className="page">
        <Skeleton lines={2} />
        <Skeleton lines={6} />
      </div>
    )
  }
  if (meeting.isError) {
    const missing = meeting.error instanceof ApiError && meeting.error.problem.status === 404
    return missing ? (
      <EmptyState icon="search" title="Meeting not found">
        It may have been removed. <Link to="/">Back to the dashboard</Link>
      </EmptyState>
    ) : (
      <ErrorState error={meeting.error} onRetry={() => void meeting.refetch()} />
    )
  }

  const data = meeting.data
  const ready = data.status === 'ready'
  return (
    <div className="page">
      <MeetingHeader
        meeting={data}
        actions={
          <DeleteMeetingButton
            meetingId={meetingId}
            onDeleted={() => navigate('/meetings', { replace: true })}
          />
        }
      />
      <OverviewCards
        meeting={data}
        onAsk={(question) => void chat.ask(question)}
        canAsk={ready && !chat.busy}
        onSelectLine={selectLine}
      />
      <div className="meeting-grid">
        <TranscriptView meetingId={meetingId} activeSeq={activeSeq} onSelectLine={selectLine} />
        <ChatPanel
          chat={chat}
          className="meeting-grid__chat"
          title="Ask about this meeting"
          scopeNote={`Answers come only from “${data.title}”.`}
          headerExtra={<EarlierChats meetingId={meetingId} chat={chat} />}
          placeholder="Ask a question about this meeting…"
          suggestions={[
            OUTCOME_QUESTIONS.decisions,
            OUTCOME_QUESTIONS.actionItems,
            'What concerns or risks were raised?',
          ]}
          onCitation={openCitation}
          disabledReason={
            ready
              ? undefined
              : data.status === 'processing'
                ? 'Available as soon as indexing finishes.'
                : 'This meeting failed to process, so it cannot be asked about.'
          }
        />
      </div>
    </div>
  )
}
