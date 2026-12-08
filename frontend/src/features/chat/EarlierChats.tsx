import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'

import { getConversation } from '../../api/client'
import { Icon } from '../../components/Icon'
import { formatRelative, plural } from '../../lib/format'
import { conversationKeys, useMeetingConversations } from './conversationQueries'
import type { Chat } from './useChat'
import './EarlierChats.css'

/**
 * "Earlier chats (3) ▾": the saved chats about one meeting. Picking one shows it in `chat`, where it
 * can be continued. The open one is marked.
 */
export function EarlierChats({ meetingId, chat }: { meetingId: string; chat: Chat }) {
  const queryClient = useQueryClient()
  const conversations = useMeetingConversations(meetingId)
  const [open, setOpen] = useState(false)
  const [failed, setFailed] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const items = conversations.data?.items ?? []

  // Close on a click outside or Escape.
  useEffect(() => {
    if (!open) return
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  async function openChat(conversationId: string) {
    setOpen(false)
    setFailed(false)
    try {
      const detail = await queryClient.fetchQuery({
        queryKey: conversationKeys.detail(conversationId),
        queryFn: ({ signal }) => getConversation(conversationId, signal),
      })
      chat.resume(detail)
    } catch {
      setFailed(true)
    }
  }

  if (!conversations.isSuccess || items.length === 0) return null
  return (
    <div className="earlier" ref={rootRef}>
      <button
        type="button"
        className="earlier__toggle"
        aria-expanded={open}
        aria-haspopup="true"
        disabled={chat.busy}
        onClick={() => setOpen((value) => !value)}
      >
        <Icon name="memory" size={14} />
        Earlier chats ({items.length})
      </button>
      {failed && (
        <span className="earlier__failed" role="alert">
          Couldn’t open that chat
        </span>
      )}
      {open && (
        <ul className="earlier__menu" aria-label="Earlier chats about this meeting">
          {items.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                className="earlier__item"
                aria-current={item.id === chat.conversationId ? 'true' : undefined}
                onClick={() => void openChat(item.id)}
              >
                <span className="earlier__title">{item.title}</span>
                <span className="earlier__meta muted">
                  {plural(Math.ceil(item.message_count / 2), 'question')} ·{' '}
                  {formatRelative(item.updated_at)}
                  {item.id === chat.conversationId && ' · open now'}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
