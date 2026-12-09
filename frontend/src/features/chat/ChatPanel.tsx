import {
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from 'react'
import { Link } from 'react-router'

import type { Citation } from '../../api/client'
import { Button } from '../../components/Button'
import { Icon } from '../../components/Icon'
import { Skeleton } from '../../components/States'
import { ChatTurnView } from './ChatTurnView'
import type { Chat } from './useChat'
import './ChatPanel.css'

const MAX_QUESTION_LENGTH = 1000

type ChatPanelProps = {
  chat: Chat
  title: string
  placeholder: string
  /** One-click questions shown before the first message. */
  suggestions: string[]
  onCitation: (citation: Citation) => void
  /** When set, asking is turned off and this says why. */
  disabledReason?: string
  /** Show which meeting each quote is from (when asking across meetings). */
  showMeetingTitles?: boolean
  /** What the answers are drawn from, e.g. "Answers come only from Q1 planning." */
  scopeNote?: string
  /** More header controls, e.g. the earlier chats about this meeting. */
  headerExtra?: ReactNode
  className?: string
}

/** Ask questions; answers stream in with citation chips and source quotes. */
export function ChatPanel({
  chat,
  title,
  placeholder,
  suggestions,
  onCitation,
  disabledReason,
  showMeetingTitles = false,
  scopeNote,
  headerExtra,
  className,
}: ChatPanelProps) {
  const [draft, setDraft] = useState('')
  const scrollRef = useRef<HTMLDivElement>(null)
  const last = chat.turns.at(-1)

  // Pages pass a new handler on every render. Turns get one that never changes, so finished
  // answers skip re-rendering while a new answer streams in or while the user types.
  const onCitationRef = useRef(onCitation)
  useLayoutEffect(() => {
    onCitationRef.current = onCitation
  })
  const openCitation = useCallback((citation: Citation) => onCitationRef.current(citation), [])

  // Follow the answer as it streams in.
  useEffect(() => {
    const box = scrollRef.current
    if (box) box.scrollTop = box.scrollHeight
  }, [last?.answer, last?.status, chat.turns.length])

  function send(event?: FormEvent) {
    event?.preventDefault()
    if (!draft.trim() || chat.busy || disabledReason) return
    void chat.ask(draft)
    setDraft('')
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) send(event)
  }

  return (
    <section className={['chat', className].filter(Boolean).join(' ')} aria-label={title}>
      <header className="chat__header">
        <h2 className="chat__title">
          <span className="chat__badge">
            <Icon name="sparkle" size={16} />
          </span>
          {title}
        </h2>
        <div className="chat__header-actions">
          {headerExtra}
          {chat.conversationId && (
            <Link
              to={`/memory?c=${chat.conversationId}`}
              className="chat__saved"
              title="This conversation is saved in Memory"
            >
              <Icon name="memory" size={14} />
              Saved
            </Link>
          )}
          {chat.turns.length > 0 && (
            <Button variant="ghost" icon="plus" onClick={chat.reset} disabled={chat.busy}>
              New chat
            </Button>
          )}
        </div>
      </header>
      {scopeNote && (
        <p className="chat__scope">
          <Icon name="file" size={14} />
          {scopeNote}
        </p>
      )}

      <div ref={scrollRef} className="chat__scroll" aria-live="polite">
        {chat.restoring ? (
          <Skeleton lines={4} />
        ) : chat.turns.length === 0 ? (
          <div className="chat__intro">
            <p className="muted">
              Answers come only from the transcripts, and every claim links to the line it came
              from.
            </p>
            <div className="chat__suggestions">
              {suggestions.map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  className="chat__suggestion"
                  disabled={Boolean(disabledReason)}
                  onClick={() => void chat.ask(suggestion)}
                >
                  <Icon name="bulb" size={16} />
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        ) : (
          chat.turns.map((turn, index) => (
            <ChatTurnView
              key={turn.id}
              turn={turn}
              isLast={index === chat.turns.length - 1}
              onRetry={chat.retry}
              onCitation={openCitation}
              showMeetingTitles={showMeetingTitles}
            />
          ))
        )}
      </div>

      <form className="chat__form" onSubmit={send}>
        {disabledReason && <p className="chat__disabled muted">{disabledReason}</p>}
        {chat.busy && !disabledReason && (
          <p className="chat__disabled muted">
            You can switch pages: the answer keeps going and is saved when it finishes.
          </p>
        )}
        <div className="chat__input">
          <label htmlFor="chat-question" className="visually-hidden">
            Your question
          </label>
          <textarea
            id="chat-question"
            rows={1}
            maxLength={MAX_QUESTION_LENGTH}
            placeholder={placeholder}
            value={draft}
            disabled={Boolean(disabledReason)}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={onKeyDown}
          />
          {chat.busy ? (
            <Button icon="stop" iconOnly aria-label="Stop the answer" onClick={chat.stop} />
          ) : (
            <Button
              type="submit"
              variant="primary"
              icon="send"
              iconOnly
              aria-label="Ask"
              disabled={!draft.trim() || Boolean(disabledReason)}
            />
          )}
        </div>
      </form>
    </section>
  )
}
