import { memo } from 'react'

import type { Citation, Route } from '../../api/client'
import { Avatar } from '../../components/Avatar'
import { Icon } from '../../components/Icon'
import { ErrorState } from '../../components/States'
import { formatClock, plural } from '../../lib/format'
import { answerParts } from './answerParts'
import type { ChatTurn } from './useChat'
import './ChatPanel.css'

const ROUTE_LABELS: Record<Route, string> = {
  factual_qa: 'Search',
  speaker_specific: 'Speaker',
  summary: 'Summary',
  decisions: 'Decisions',
  action_items: 'Action items',
}

type ChatTurnViewProps = {
  turn: ChatTurn
  isLast?: boolean
  onRetry?: () => void
  onCitation: (citation: Citation) => void
  showMeetingTitles?: boolean
}

/**
 * One question and its answer: streamed text with citation chips, sources, and states.
 * Memoised: a finished turn keeps the same object, so it is not redrawn for each new token.
 */
export const ChatTurnView = memo(function ChatTurnView({
  turn,
  isLast = false,
  onRetry,
  onCitation,
  showMeetingTitles = false,
}: ChatTurnViewProps) {
  const streaming = turn.status === 'streaming'
  const rewritten =
    turn.standaloneQuestion && turn.standaloneQuestion.trim() !== turn.question.trim()
  const citations = turn.citations ?? []
  const remembered = turn.historyUsed !== null && turn.historyUsed > 0

  return (
    <article className="turn">
      <p className="turn__question">{turn.question}</p>

      <div className={turn.answered === false ? 'turn__answer is-uncovered' : 'turn__answer'}>
        {(turn.route || rewritten || remembered) && (
          <p className="turn__meta">
            {turn.route && <span className="turn__route">{ROUTE_LABELS[turn.route]}</span>}
            {remembered && (
              <span className="turn__memory" title="Short-term memory: earlier messages it used">
                <Icon name="memory" size={12} /> Remembered{' '}
                {plural(turn.historyUsed ?? 0, 'earlier message')}
              </span>
            )}
            {rewritten && <span className="muted">Understood as “{turn.standaloneQuestion}”</span>}
          </p>
        )}

        {turn.answer ? (
          <p className="turn__text">
            {answerParts(turn.answer, turn.citations).map((part, index) =>
              part.kind === 'text' ? (
                <span key={index}>{part.text}</span>
              ) : part.kind === 'pending' ? (
                <span key={index} className="chip chip--pending" aria-hidden="true" />
              ) : (
                part.citations.map((citation) => (
                  <CitationChip
                    key={`${index}-${citation.label}`}
                    citation={citation}
                    onClick={onCitation}
                  />
                ))
              ),
            )}
            {streaming && <span className="turn__caret" aria-hidden="true" />}
          </p>
        ) : (
          streaming && (
            <p className="turn__thinking muted">
              <span className="turn__dots" aria-hidden="true" />
              {turn.route ? 'Searching the transcripts…' : 'Understanding the question…'}
            </p>
          )
        )}

        {turn.answered === false && (
          <p className="turn__note muted">
            <Icon name="alert" size={14} /> Not covered by the transcripts, so no answer was
            guessed.
          </p>
        )}

        {turn.status === 'stopped' && <p className="turn__note muted">Stopped.</p>}

        {turn.status === 'error' && (
          <ErrorState error={turn.error} onRetry={isLast ? onRetry : undefined} />
        )}

        {citations.length > 0 && (
          <div className="sources">
            <p className="sources__title muted">Sources</p>
            {citations.map((citation) => (
              <figure key={citation.label} className="source">
                <blockquote>
                  <Icon name="quote" size={14} />
                  {citation.quote}
                </blockquote>
                <figcaption>
                  <Avatar name={citation.speaker} size={20} />
                  <span>
                    {citation.speaker} ·{' '}
                    <span className="mono">{formatClock(citation.start_s)}</span>
                    {showMeetingTitles && (
                      <span className="muted"> · {citation.meeting_title}</span>
                    )}
                  </span>
                  <button
                    type="button"
                    className="source__jump"
                    onClick={() => onCitation(citation)}
                  >
                    <Icon name="jump" size={14} />
                    Jump to timestamp
                  </button>
                </figcaption>
              </figure>
            ))}
          </div>
        )}
      </div>
    </article>
  )
})

function CitationChip({
  citation,
  onClick,
}: {
  citation: Citation
  onClick: (citation: Citation) => void
}) {
  return (
    <button
      type="button"
      className="chip"
      title={`${citation.meeting_title}: “${citation.quote}”`}
      onClick={() => onClick(citation)}
    >
      {citation.speaker} · {formatClock(citation.start_s)}
    </button>
  )
}
