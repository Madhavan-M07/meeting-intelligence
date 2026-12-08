import { useEffect, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router'

import type { Citation } from '../../api/client'
import { ErrorState } from '../../components/States'
import { ChatPanel } from '../../features/chat/ChatPanel'
import { useConversation } from '../../features/chat/conversationQueries'
import { useChat } from '../../features/chat/useChat'
import { useMeetingStats } from '../../features/meetings/queries'
import './pages.css'

const SUGGESTIONS = [
  'What decisions were made across all meetings?',
  'Which action items are open, and who owns them?',
  'What risks or blockers were raised?',
  'What did the team say about the launch date?',
]

/**
 * Ask across every ready meeting; citations open the meeting at the cited line.
 * `?q=...` sends a question right away. `?c=<conversation id>` is the open conversation: it is
 * set once the first answer is saved, so refresh, bookmarks and back/forward reopen that chat.
 */
export function AskPage() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  // Reopen the last conversation on return, unless the URL brings a new question or a saved one.
  const chat = useChat({ rememberAs: 'ask', restore: !params.has('q') && !params.has('c') })
  const stats = useMeetingStats()
  const asked = useRef(false)
  /** The conversation id from the URL that the chat already shows (or is loading). */
  const shown = useRef<string | null>(null)

  // A question handed over from the dashboard (`/ask?q=...`) is sent once, then removed from the URL.
  const initial = params.get('q')
  const { ask } = chat
  useEffect(() => {
    if (!initial || asked.current) return
    asked.current = true
    void ask(initial)
    setParams({}, { replace: true })
  }, [initial, ask, setParams])

  // URL -> chat: a conversation in the URL (from Memory, a bookmark, back/forward) is shown once loaded.
  const continueId = params.get('c')
  const saved = useConversation(continueId)
  const { resume } = chat
  useEffect(() => {
    if (!saved.data || shown.current === saved.data.id) return
    shown.current = saved.data.id
    resume(saved.data)
  }, [saved.data, resume])

  // Chat -> URL: once the chat has an id (first answer saved, or reopened), put it in the URL.
  // Not while the URL points at another conversation that is still loading.
  const { conversationId } = chat
  useEffect(() => {
    if (!conversationId || conversationId === continueId) return
    if (continueId !== null && shown.current !== continueId) return
    shown.current = conversationId
    setParams({ c: conversationId }, { replace: true })
  }, [conversationId, continueId, setParams])

  /** A new chat is a new history entry, so Back returns to the previous conversation. */
  const startNewChat = () => {
    chat.reset()
    if (continueId) navigate('/ask')
  }

  function openCitation(citation: Citation) {
    navigate(`/meetings/${citation.meeting_id}?line=${citation.seq}`)
  }

  const noMeetings = stats.isSuccess && stats.data.ready === 0
  return (
    <div className="page ask-page">
      <header className="page__header">
        <h1 className="page__title">Ask AI</h1>
        <p className="muted">
          Questions across all ready meetings
          {stats.data ? ` (${stats.data.ready})` : ''}. Follow-up questions keep the context.
        </p>
      </header>
      {saved.isError && <ErrorState error={saved.error} onRetry={() => void saved.refetch()} />}
      <ChatPanel
        chat={{ ...chat, reset: startNewChat }}
        className="ask-page__chat"
        title="Ask about your meetings"
        placeholder="Ask anything about your meetings…"
        suggestions={SUGGESTIONS}
        onCitation={openCitation}
        showMeetingTitles
        disabledReason={
          noMeetings ? 'Upload a meeting and wait until it is ready to ask.' : undefined
        }
      />
    </div>
  )
}
