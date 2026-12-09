import type { ActionItem, Decision, OutcomeSource } from '../../api/client'
import { SpeakerTag } from '../../components/Avatar'
import { Icon } from '../../components/Icon'
import { formatClock } from '../../lib/format'
import './OutcomeLists.css'

type SelectLine = (seq: number) => void

/** Stored decisions (ADR 0006), each with links to the lines where it was made. */
export function DecisionList({
  decisions,
  onSelectLine,
}: {
  decisions: Decision[]
  onSelectLine: SelectLine
}) {
  return (
    <ul className="outcomes" aria-label="Decisions">
      {decisions.map((decision) => (
        <li key={decision.id} className="outcome">
          <p className="outcome__text">{decision.text}</p>
          <div className="outcome__meta">
            {decision.made_by.map((name) => (
              <SpeakerTag key={name} name={name} />
            ))}
            <Sources sources={decision.sources} onSelectLine={onSelectLine} />
          </div>
        </li>
      ))}
    </ul>
  )
}

/** Stored action items: task, owner, deadline as said, and links to their source lines. */
export function ActionItemList({
  items,
  onSelectLine,
}: {
  items: ActionItem[]
  onSelectLine: SelectLine
}) {
  return (
    <ul className="outcomes" aria-label="Action items">
      {items.map((item) => (
        <li key={item.id} className="outcome">
          <p className="outcome__text">{item.task}</p>
          <div className="outcome__meta">
            {item.owner ? (
              <SpeakerTag name={item.owner} />
            ) : (
              <span className="outcome__none">No owner named</span>
            )}
            {item.due_text && (
              <span className="outcome__due">
                <Icon name="calendar" size={12} />
                {item.due_text}
              </span>
            )}
            <Sources sources={item.sources} onSelectLine={onSelectLine} />
          </div>
        </li>
      ))}
    </ul>
  )
}

function Sources({
  sources,
  onSelectLine,
}: {
  sources: OutcomeSource[]
  onSelectLine: SelectLine
}) {
  return (
    <span className="outcome__sources">
      {sources.map((source) => (
        <button
          key={source.seq}
          type="button"
          className="outcome__source mono"
          title={`Show ${source.speaker}'s line at ${formatClock(source.start_s)}`}
          aria-label={`Show ${source.speaker}'s line at ${formatClock(source.start_s)}`}
          onClick={() => onSelectLine(source.seq)}
        >
          <Icon name="jump" size={11} />
          {formatClock(source.start_s)}
        </button>
      ))}
    </span>
  )
}
