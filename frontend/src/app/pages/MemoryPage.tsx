import { useNavigate, useSearchParams } from 'react-router'

import type { Citation } from '../../api/client'
import { Card } from '../../components/Card'
import { Icon, type IconName } from '../../components/Icon'
import { MetricRow, MetricTile } from '../../components/MetricTile'
import { Tabs } from '../../components/Tabs'
import { ConversationHistory } from '../../features/chat/ConversationHistory'
import { useConversationList } from '../../features/chat/conversationQueries'
import { PeopleDirectory } from '../../features/meetings/PeopleDirectory'
import { useMeetingStats, usePeople } from '../../features/meetings/queries'
import { formatDuration } from '../../lib/format'
import './pages.css'

type Tab = 'conversations' | 'knowledge' | 'analytics'

const TABS: { key: Tab; label: string; icon: IconName }[] = [
  { key: 'conversations', label: 'Conversations', icon: 'chat' },
  { key: 'knowledge', label: 'Knowledge', icon: 'bulb' },
  { key: 'analytics', label: 'Analytics', icon: 'chart' },
]

function isTab(value: string | null): value is Tab {
  return TABS.some((tab) => tab.key === value)
}

/** What the assistant remembers: past conversations, knowledge from meetings, and usage. */
export function MemoryPage() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const requested = params.get('tab')
  const tab: Tab = isTab(requested) ? requested : 'conversations'
  const memory = useMemoryNumbers()

  function openCitation(citation: Citation) {
    navigate(`/meetings/${citation.meeting_id}?line=${citation.seq}`)
  }

  return (
    <div className="page">
      <header className="page__header">
        <h1 className="page__title">Memory</h1>
        <p className="muted">
          What the assistant remembers, kept in the database and grounded in your transcripts.
        </p>
      </header>

      <section className="memory-types" aria-label="How memory works">
        <MemoryType
          icon="clock"
          name="Short-term"
          value="Current chat"
          text="Each follow-up is sent with the latest messages of its conversation, so “and what about Chen?” makes sense."
        />
        <MemoryType
          icon="chat"
          name="Episodic"
          value={memory.conversations}
          text="Every conversation is saved with its answers and sources. Reopen it, continue it, or forget it."
        />
        <MemoryType
          icon="bulb"
          name="Semantic"
          value={memory.people}
          text="Facts drawn from meetings: who took part where. Decisions, action items and topics are next."
        />
        <MemoryType
          icon="memory"
          name="Long-term"
          value={memory.meetings}
          text="Transcripts, the search index and conversations live in Postgres and survive restarts."
        />
      </section>

      <Tabs
        label="Memory"
        tabs={TABS}
        active={tab}
        onChange={(key) => setParams({ tab: key }, { replace: true })}
      />

      {tab === 'conversations' && (
        <ConversationHistory
          initialId={params.get('c')}
          onContinue={(id) => navigate(`/ask?c=${id}`)}
          onCitation={openCitation}
        />
      )}

      {tab === 'knowledge' && (
        <div className="memory-stack">
          <Card title="People" icon="users">
            <PeopleDirectory />
          </Card>
          <Card title="Decisions, action items and topics" icon="decision">
            <p className="muted memory-note">
              Coming next: every decision, action item and topic extracted from each meeting,
              searchable in one place and linked to the transcript line it came from. Until then,
              ask for them in Ask AI.
            </p>
          </Card>
        </div>
      )}

      {tab === 'analytics' && (
        <div className="memory-stack">
          <MetricRow label="Usage">
            <MetricTile icon="chat" label="Conversations" value={memory.conversations} />
            <MetricTile icon="sparkle" label="Questions asked" value={memory.questions} />
            <MetricTile icon="meetings" label="Meetings remembered" value={memory.meetings} />
            <MetricTile icon="clock" label="Time analysed" value={memory.time} />
          </MetricRow>
          <Card title="Answer quality" icon="chart">
            <p className="muted memory-note">
              Coming next, from a trace of every question: how often answers are grounded, response
              time per step, and which model answered.
            </p>
          </Card>
        </div>
      )}
    </div>
  )
}

type MemoryTypeProps = { icon: IconName; name: string; value: string; text: string }

function MemoryType({ icon, name, value, text }: MemoryTypeProps) {
  return (
    <div className="memory-type">
      <div className="memory-type__head">
        <span className="memory-type__icon">
          <Icon name={icon} size={16} />
        </span>
        <span className="memory-type__name">{name}</span>
      </div>
      <div className="memory-type__value">{value}</div>
      <p className="muted">{text}</p>
    </div>
  )
}

/** Live counts for the memory cards and analytics, from requests other screens already use. */
function useMemoryNumbers() {
  const conversations = useConversationList('')
  const stats = useMeetingStats()
  const people = usePeople()

  const loaded = conversations.data?.pages.flatMap((page) => page.items)
  const more = conversations.hasNextPage ? '+' : ''
  const questions = loaded?.reduce((sum, c) => sum + c.message_count / 2, 0)
  const loading = '…'

  return {
    conversations: loaded ? `${loaded.length}${more} saved` : loading,
    questions: questions !== undefined ? `${questions}${more}` : loading,
    people: people.data ? `${people.data.length} people` : loading,
    meetings: stats.data ? `${stats.data.total}${stats.data.more ? '+' : ''} meetings` : loading,
    time: stats.data ? formatDuration(stats.data.totalSeconds) : loading,
  }
}
