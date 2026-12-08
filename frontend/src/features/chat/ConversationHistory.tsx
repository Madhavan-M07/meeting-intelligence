import { useDeferredValue, useState } from 'react'

import type { Citation, ConversationListItem } from '../../api/client'
import { Button } from '../../components/Button'
import { Icon } from '../../components/Icon'
import { EmptyState, ErrorState, Skeleton } from '../../components/States'
import { formatDate, formatRelative, plural } from '../../lib/format'
import { ChatTurnView } from './ChatTurnView'
import { useConversation, useConversationList, useDeleteConversation } from './conversationQueries'
import { turnsFromMessages } from './useChat'
import './ConversationHistory.css'

type ConversationHistoryProps = {
  /** Open this conversation first (e.g. `/memory?c=...`). */
  initialId?: string | null
  onContinue: (conversationId: string) => void
  onCitation: (citation: Citation) => void
}

/** Episodic memory: every saved conversation, searchable; open one to read, continue or forget it. */
export function ConversationHistory({
  initialId,
  onContinue,
  onCitation,
}: ConversationHistoryProps) {
  const [search, setSearch] = useState('')
  const query = useDeferredValue(search.trim())
  const [picked, setPicked] = useState<string | null>(initialId ?? null)
  const list = useConversationList(query)
  const items = list.data?.pages.flatMap((page) => page.items) ?? []
  const selectedId = picked ?? items[0]?.id ?? null

  return (
    <div className="history">
      <section className="history__list" aria-label="Saved conversations">
        <label className="history__search">
          <Icon name="search" size={16} />
          <span className="visually-hidden">Search conversations</span>
          <input
            type="search"
            placeholder="Search conversations…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>

        {list.isPending ? (
          <Skeleton lines={6} />
        ) : list.isError ? (
          <ErrorState error={list.error} onRetry={() => void list.refetch()} />
        ) : items.length === 0 ? (
          <EmptyState icon="chat" title={query ? 'No matches' : 'Nothing remembered yet'}>
            {query
              ? 'No conversation title contains that text.'
              : 'Ask a question; the conversation is saved here automatically.'}
          </EmptyState>
        ) : (
          <ul className="history__items">
            {items.map((item) => (
              <li key={item.id}>
                <ConversationRow
                  item={item}
                  selected={item.id === selectedId}
                  onSelect={() => setPicked(item.id)}
                />
              </li>
            ))}
          </ul>
        )}
        {list.hasNextPage && (
          <Button onClick={() => void list.fetchNextPage()} disabled={list.isFetchingNextPage}>
            {list.isFetchingNextPage ? 'Loading…' : 'Load more'}
          </Button>
        )}
      </section>

      <ConversationViewer
        id={selectedId}
        onContinue={onContinue}
        onCitation={onCitation}
        onForgotten={() => setPicked(null)}
      />
    </div>
  )
}

type RowProps = { item: ConversationListItem; selected: boolean; onSelect: () => void }

function ConversationRow({ item, selected, onSelect }: RowProps) {
  return (
    <button
      type="button"
      className={selected ? 'history__row is-selected' : 'history__row'}
      aria-current={selected ? 'true' : undefined}
      onClick={onSelect}
    >
      <span className="history__row-title">{item.title}</span>
      <span className="history__row-meta muted">
        {plural(item.message_count / 2, 'question')} · {scopeLabel(item)} ·{' '}
        {formatRelative(item.updated_at)}
      </span>
    </button>
  )
}

type ViewerProps = {
  id: string | null
  onContinue: (conversationId: string) => void
  onCitation: (citation: Citation) => void
  onForgotten: () => void
}

function ConversationViewer({ id, onContinue, onCitation, onForgotten }: ViewerProps) {
  const conversation = useConversation(id)
  const forget = useDeleteConversation()
  const [confirming, setConfirming] = useState(false)

  if (id === null) {
    return (
      <section className="history__viewer">
        <EmptyState icon="memory" title="Select a conversation">
          Its questions, answers and sources appear here.
        </EmptyState>
      </section>
    )
  }
  if (conversation.isPending) {
    return (
      <section className="history__viewer">
        <Skeleton lines={8} />
      </section>
    )
  }
  if (conversation.isError) {
    return (
      <section className="history__viewer">
        <ErrorState error={conversation.error} onRetry={() => void conversation.refetch()} />
      </section>
    )
  }

  const detail = conversation.data
  const turns = turnsFromMessages(detail)

  function forgetIt() {
    if (!confirming) {
      setConfirming(true)
      return
    }
    forget.mutate(detail.id, {
      onSuccess: () => {
        setConfirming(false)
        onForgotten()
      },
    })
  }

  return (
    <section className="history__viewer" aria-label={detail.title}>
      <header className="history__viewer-header">
        <div>
          <h2 className="history__viewer-title">{detail.title}</h2>
          <p className="muted history__viewer-meta">
            Started {formatDate(detail.created_at)} · {plural(turns.length, 'question')} ·{' '}
            {scopeLabel(detail)}
          </p>
        </div>
        <div className="history__actions">
          <Button
            variant="ghost"
            icon="trash"
            onClick={forgetIt}
            onBlur={() => setConfirming(false)}
            disabled={forget.isPending}
          >
            {confirming ? 'Click again to forget' : 'Forget'}
          </Button>
          <Button variant="primary" icon="chat" onClick={() => onContinue(detail.id)}>
            Continue
          </Button>
        </div>
      </header>
      {forget.isError && <ErrorState error={forget.error} />}
      <div className="history__turns">
        {turns.map((turn) => (
          <ChatTurnView key={turn.id} turn={turn} onCitation={onCitation} showMeetingTitles />
        ))}
      </div>
    </section>
  )
}

function scopeLabel(item: ConversationListItem): string {
  return item.scope_meeting_ids ? plural(item.scope_meeting_ids.length, 'meeting') : 'All meetings'
}
