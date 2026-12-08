import type { MeetingDetail } from '../../api/client'
import { Avatar } from '../../components/Avatar'
import { Card } from '../../components/Card'
import { Icon } from '../../components/Icon'
import { formatDuration } from '../../lib/format'
import { speakerColor } from '../../lib/speakers'
import { OUTCOME_QUESTIONS } from './questions'
import './OverviewCards.css'

type OverviewCardsProps = {
  meeting: MeetingDetail
  /** Sends a question to the Ask panel. */
  onAsk: (question: string) => void
  canAsk: boolean
}

/** Summary, decisions, action items and speakers, as in the design's overview row. */
export function OverviewCards({ meeting, onAsk, canAsk }: OverviewCardsProps) {
  return (
    <div className="overview">
      <Card title="Summary" icon="summary">
        {meeting.summary ? (
          <p className="overview__summary">{meeting.summary}</p>
        ) : meeting.status !== 'failed' && meeting.summary_status === 'pending' ? (
          <p className="muted">
            {meeting.status === 'processing'
              ? 'Written by AI right after indexing.'
              : 'The AI is writing the summary; it appears here when done.'}
          </p>
        ) : (
          <AskInstead
            text="No summary yet. Ask for one now, or write it again from the dashboard."
            question={OUTCOME_QUESTIONS.summary}
            onAsk={onAsk}
            canAsk={canAsk}
          />
        )}
      </Card>

      <Card title="Decisions" icon="decision">
        <AskInstead
          text="Find every decision, each linked to the line where it was made."
          question={OUTCOME_QUESTIONS.decisions}
          onAsk={onAsk}
          canAsk={canAsk}
        />
      </Card>

      <Card title="Action items" icon="task">
        <AskInstead
          text="List tasks with their owner and due date, each linked to its source."
          question={OUTCOME_QUESTIONS.actionItems}
          onAsk={onAsk}
          canAsk={canAsk}
        />
      </Card>

      <Card title="Speakers" icon="users">
        <ul className="talk-time">
          {meeting.speakers.map((speaker) => (
            <li key={speaker.name}>
              <Avatar name={speaker.name} size={24} />
              <div className="talk-time__body">
                <div className="talk-time__row">
                  <span className="talk-time__name">{speaker.name}</span>
                  <span className="muted mono">{Math.round(speaker.talk_time_pct)}%</span>
                </div>
                <div
                  className="talk-time__bar"
                  role="img"
                  aria-label={`${speaker.name}: ${Math.round(speaker.talk_time_pct)}% of talk time`}
                >
                  <span
                    style={{
                      width: `${speaker.talk_time_pct}%`,
                      background: speakerColor(speaker.name),
                    }}
                  />
                </div>
                <span className="talk-time__detail muted">
                  {formatDuration(speaker.talk_time_s)} · {speaker.utterance_count} turns
                </span>
              </div>
            </li>
          ))}
        </ul>
      </Card>

      {meeting.topics.length > 0 && (
        <Card title="Key topics" icon="bulb" className="overview__topics">
          <div className="topics">
            {meeting.topics.map((topic) => (
              <button
                key={topic}
                type="button"
                className="topic"
                disabled={!canAsk}
                onClick={() => onAsk(`What was discussed about ${topic}?`)}
              >
                {topic}
              </button>
            ))}
          </div>
        </Card>
      )}
    </div>
  )
}

type AskInsteadProps = {
  text: string
  question: string
  onAsk: (question: string) => void
  canAsk: boolean
}

function AskInstead({ text, question, onAsk, canAsk }: AskInsteadProps) {
  return (
    <div className="ask-instead">
      <p className="muted">{text}</p>
      <button
        type="button"
        className="ask-instead__button"
        disabled={!canAsk}
        onClick={() => onAsk(question)}
      >
        <Icon name="sparkle" size={14} />
        Ask AI
      </button>
    </div>
  )
}
