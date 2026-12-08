import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'

import {
  ApiError,
  askQuestion,
  type ChatEvent,
  type Citation,
  type ConversationDetail,
  type Route,
} from '../../api/client'
import { conversationKeys, useConversation } from './conversationQueries'
import { rememberConversation, rememberedConversation } from './rememberedChat'

export type TurnStatus = 'streaming' | 'done' | 'error' | 'stopped'

/** One question and its answer. */
export type ChatTurn = {
  id: number
  question: string
  answer: string
  /** null until the `citations` event arrives. */
  citations: Citation[] | null
  route: Route | null
  /** The question as the backend understood it (follow-ups are made standalone). */
  standaloneQuestion: string | null
  /** Earlier messages the model was given for this answer (short-term memory). */
  historyUsed: number | null
  /** false = the meetings don't cover the question. */
  answered: boolean | null
  status: TurnStatus
  error: unknown
}

export type ChatOptions = {
  /** A new conversation is limited to these meetings (all meetings when missing). */
  meetingIds?: string[]
  /** Remember the open conversation under this name (per browser tab) and reopen it on return. */
  rememberAs?: string
  /** false = don't reopen the remembered conversation, e.g. when the URL asks for another one. */
  restore?: boolean
}

/**
 * One conversation. The server remembers it (episodic memory) and gives the model its recent
 * messages (short-term memory); the browser only keeps the `conversation_id` to continue it.
 */
export function useChat({ meetingIds, rememberAs, restore = true }: ChatOptions = {}) {
  const queryClient = useQueryClient()
  const [turns, setTurnsState] = useState<ChatTurn[]>([])
  const [conversationId, setConversationIdState] = useState<string | null>(null)
  const turnsRef = useRef<ChatTurn[]>([])
  const conversationRef = useRef<string | null>(null)
  const controllerRef = useRef<AbortController | null>(null)
  const nextId = useRef(1)
  const scope = meetingIds?.join(',')

  // Read once, when the page opens.
  const [restoreId] = useState(() =>
    rememberAs && restore ? rememberedConversation(rememberAs) : null,
  )
  const remembered = useConversation(restoreId)
  const restored = useRef(false)

  const setTurns = useCallback((change: (turns: ChatTurn[]) => ChatTurn[]) => {
    setTurnsState((previous) => {
      const next = change(previous)
      turnsRef.current = next
      return next
    })
  }, [])

  const setConversationId = useCallback(
    (id: string | null) => {
      conversationRef.current = id
      setConversationIdState(id)
      if (rememberAs) rememberConversation(rememberAs, id)
    },
    [rememberAs],
  )

  const ask = useCallback(
    async (rawQuestion: string) => {
      const question = rawQuestion.trim()
      if (!question || controllerRef.current) return

      const id = nextId.current++
      const update = (patch: Partial<ChatTurn>) =>
        setTurns((all) => all.map((turn) => (turn.id === id ? { ...turn, ...patch } : turn)))
      setTurns((all) => [...all, newTurn(id, question)])

      const controller = new AbortController()
      controllerRef.current = controller
      let answer = ''
      let savedIn: string | null = null
      let failed = false
      try {
        const continuing = conversationRef.current
        const request = {
          question,
          conversation_id: continuing,
          meeting_ids: continuing || !scope ? null : scope.split(','),
        }
        for await (const event of askQuestion(request, controller.signal)) {
          if (event.type === 'token') {
            answer += event.text
            update({ answer })
          } else {
            if (event.type === 'meta') savedIn = event.conversation_id
            if (event.type === 'error') failed = true
            update(applyEvent(event))
          }
        }
        // The stream has ended: no citations event means nothing was cited.
        setTurns((all) =>
          all.map((turn) =>
            turn.id === id
              ? {
                  ...turn,
                  citations: turn.citations ?? [],
                  status: turn.status === 'streaming' ? 'done' : turn.status,
                }
              : turn,
          ),
        )
        // The server saves the exchange before `done`; from now on, follow-ups continue it.
        if (!failed && savedIn) {
          setConversationId(savedIn)
          void queryClient.invalidateQueries({ queryKey: conversationKeys.all })
        }
      } catch (error) {
        const stopped = controller.signal.aborted
        update(stopped ? { status: 'stopped', citations: [] } : { status: 'error', error })
      } finally {
        controllerRef.current = null
      }
    },
    [scope, setTurns, setConversationId, queryClient],
  )

  const stop = useCallback(() => controllerRef.current?.abort(), [])

  /** Ask the last question again (after an error or a stop). */
  const retry = useCallback(() => {
    const last = turnsRef.current.at(-1)
    if (!last || controllerRef.current) return
    setTurns((all) => all.slice(0, -1))
    void ask(last.question)
  }, [ask, setTurns])

  /** Start over: a new conversation. */
  const reset = useCallback(() => {
    controllerRef.current?.abort()
    setTurns(() => [])
    setConversationId(null)
  }, [setTurns, setConversationId])

  /** Show a saved conversation and continue it. */
  const resume = useCallback(
    (detail: ConversationDetail) => {
      controllerRef.current?.abort()
      const saved = turnsFromMessages(detail, nextId.current)
      nextId.current += saved.length
      setTurns(() => saved)
      setConversationId(detail.id)
    },
    [setTurns, setConversationId],
  )

  // Reopen the remembered conversation once the server's current copy has loaded, unless a
  // question was asked meanwhile. A deleted one (404) is forgotten.
  const { data: rememberedDetail, isFetching, error: rememberedError } = remembered
  useEffect(() => {
    if (!restoreId || !rememberAs || restored.current) return
    if (rememberedError) {
      restored.current = true
      const gone = rememberedError instanceof ApiError && rememberedError.problem.status === 404
      if (gone) rememberConversation(rememberAs, null)
      return
    }
    if (!rememberedDetail || isFetching) return
    restored.current = true
    if (turnsRef.current.length === 0) resume(rememberedDetail)
  }, [restoreId, rememberAs, rememberedDetail, isFetching, rememberedError, resume])

  const restoring =
    restoreId !== null &&
    turns.length === 0 &&
    !rememberedError &&
    (!rememberedDetail || isFetching)
  const busy = turns.at(-1)?.status === 'streaming'
  return { turns, busy, restoring, conversationId, ask, stop, retry, reset, resume }
}

export type Chat = ReturnType<typeof useChat>

function newTurn(id: number, question: string): ChatTurn {
  return {
    id,
    question,
    answer: '',
    citations: null,
    route: null,
    standaloneQuestion: null,
    historyUsed: null,
    answered: null,
    status: 'streaming',
    error: null,
  }
}

function applyEvent(event: Exclude<ChatEvent, { type: 'token' }>): Partial<ChatTurn> {
  switch (event.type) {
    case 'meta':
      return {
        route: event.route,
        standaloneQuestion: event.standalone_question,
        historyUsed: event.history_used,
      }
    case 'citations':
      return { citations: event.citations }
    case 'done':
      return { answered: event.answered, status: 'done' }
    case 'error':
      return { status: 'error', error: new ApiError(event.problem) }
  }
}

/** Saved messages (question, answer, question, answer…) as finished turns, ids from `firstId`. */
export function turnsFromMessages(detail: ConversationDetail, firstId = 1): ChatTurn[] {
  const turns: ChatTurn[] = []
  for (const message of detail.messages) {
    if (message.role === 'user') {
      const id = firstId + turns.length
      turns.push({ ...newTurn(id, message.text), status: 'done', citations: [] })
      continue
    }
    const last = turns.at(-1)
    if (!last) continue
    last.answer = message.text
    last.citations = message.citations
    last.answered = message.answered ?? null
  }
  return turns
}
