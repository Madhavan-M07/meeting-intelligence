import { useNavigate, useSearchParams } from 'react-router'

import type { Citation } from '../../api/client'
import { Button } from '../../components/Button'
import { EmptyState, Skeleton } from '../../components/States'
import { ChatPanel } from '../../features/chat/ChatPanel'
import { EarlierChats } from '../../features/chat/EarlierChats'
import { useChat } from '../../features/chat/useChat'
import { MeetingBriefing } from '../../features/meetings/MeetingBriefing'
import { MeetingPicker } from '../../features/meetings/MeetingPicker'
import { StatTiles } from '../../features/meetings/StatTiles'
import { UploadCard } from '../../features/meetings/UploadCard'
import { useMeeting, useRecentMeetings } from '../../features/meetings/queries'
import { OUTCOME_QUESTIONS } from '../../features/outcomes/questions'
import './pages.css'

/** The meeting the dashboard was last talking about, for this browser tab. */
const LAST_MEETING_KEY = 'dashboard:meeting'

function lastMeeting(): string | null {
  try {
    return sessionStorage.getItem(LAST_MEETING_KEY)
  } catch {
    return null
  }
}

function rememberMeeting(meetingId: string) {
  try {
    sessionStorage.setItem(LAST_MEETING_KEY, meetingId)
  } catch {
    // Not remembered: the dashboard then opens on the newest meeting.
  }
}

/**
 * Talk about one meeting at a time. "Talking about" picks it (`?m=<id>`, else the last one, else
 * the newest); its live briefing is on the left and a chat that only uses that meeting on the
 * right. All meetings are on the Meetings page; questions across meetings go to Ask AI.
 */
export function DashboardPage() {
  const [params, setParams] = useSearchParams()
  const newest = useRecentMeetings(1)
  const selectedId = params.get('m') ?? lastMeeting() ?? newest.data?.[0]?.id ?? null
  const uploading = params.get('upload') === '1'

  function update(change: (next: URLSearchParams) => void) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        change(next)
        return next
      },
      { replace: true },
    )
  }

  function select(meetingId: string) {
    rememberMeeting(meetingId)
    update((next) => {
      next.set('m', meetingId)
      next.delete('upload')
    })
  }

  function setUploading(open: boolean) {
    update((next) => {
      if (open) next.set('upload', '1')
      else next.delete('upload')
    })
  }

  // A meeting named in the URL (or remembered) shows at once; otherwise wait for the newest.
  const noMeetings = !selectedId && newest.isSuccess && newest.data.length === 0
  return (
    <div className="page">
      <header className="page__header">
        <h1 className="page__title">Dashboard</h1>
        <p className="muted">
          Pick a meeting and talk to it: every answer comes from that meeting only and cites who
          said it, and when.
        </p>
      </header>
      <StatTiles />

      {!selectedId && newest.isPending ? (
        <Skeleton lines={4} />
      ) : noMeetings ? (
        <div className="dashboard-start">
          <UploadCard onUploaded={select} />
          <EmptyState icon="sparkle" title="Your first meeting starts here">
            Upload a transcript. You will see it being analysed live, get a short summary, and can
            chat about it right away.
          </EmptyState>
        </div>
      ) : (
        <>
          <div className="dashboard-bar">
            {selectedId ? (
              <SelectedPicker meetingId={selectedId} onSelect={select} />
            ) : (
              <MeetingPicker current={null} onSelect={select} />
            )}
            <Button
              variant={uploading ? 'secondary' : 'primary'}
              icon={uploading ? 'close' : 'upload'}
              onClick={() => setUploading(!uploading)}
            >
              {uploading ? 'Close upload' : 'Upload transcript'}
            </Button>
          </div>

          {uploading && (
            <div className="dashboard-upload">
              <UploadCard onUploaded={select} />
            </div>
          )}

          {selectedId && <MeetingWorkspace key={selectedId} meetingId={selectedId} />}
        </>
      )}
    </div>
  )
}

/** The picker, showing the selected meeting's title (shared with the briefing's request). */
function SelectedPicker({
  meetingId,
  onSelect,
}: {
  meetingId: string
  onSelect: (meetingId: string) => void
}) {
  const meeting = useMeeting(meetingId)
  return <MeetingPicker current={meeting.data ?? null} onSelect={onSelect} />
}

/** One meeting: its briefing and a chat about it. Keyed by meeting, so switching starts fresh. */
function MeetingWorkspace({ meetingId }: { meetingId: string }) {
  const meeting = useMeeting(meetingId)
  // The same remembered chat as on the meeting's own page.
  const chat = useChat({ meetingIds: [meetingId], rememberAs: `meeting:${meetingId}` })
  const navigate = useNavigate()
  const data = meeting.data

  function openCitation(citation: Citation) {
    navigate(`/meetings/${citation.meeting_id}?line=${citation.seq}`)
  }

  return (
    <div className="dashboard-grid">
      <MeetingBriefing meetingId={meetingId} />
      <ChatPanel
        chat={chat}
        className="dashboard-grid__chat"
        title="Chat about this meeting"
        scopeNote={
          data
            ? `Answers come only from “${data.title}”. To ask across all meetings, use Ask AI.`
            : undefined
        }
        headerExtra={<EarlierChats meetingId={meetingId} chat={chat} />}
        placeholder={data ? `Ask about “${data.title}”…` : 'Ask about this meeting…'}
        suggestions={[
          OUTCOME_QUESTIONS.summary,
          OUTCOME_QUESTIONS.decisions,
          OUTCOME_QUESTIONS.actionItems,
          'What concerns or risks were raised?',
        ]}
        onCitation={openCitation}
        disabledReason={
          !data || data.status === 'ready'
            ? undefined
            : data.status === 'processing'
              ? 'You can chat as soon as indexing finishes (a few seconds).'
              : 'This meeting failed to process, so it cannot be asked about.'
        }
      />
    </div>
  )
}
