/**
 * Every call the frontend makes to the backend (and, through it, to the AI) lives in this file.
 * All of them go through one function, `send`, so the base path, headers and error handling
 * (RFC 9457 problem details) are in exactly one place. Components never call `fetch` directly:
 * they use these functions through TanStack Query hooks.
 *
 * Request/response types are generated from the backend's OpenAPI spec (`npm run gen:api`).
 * The chat stream's event payloads are not in OpenAPI, so they are typed by hand below
 * (docs/api.md, section 5; backend/app/api/schemas/chat.py).
 */

import { createSseParser } from '../lib/sse'
import type { components } from './schema'

type Schemas = components['schemas']

export type HealthResponse = Schemas['HealthResponse']
export type MeetingStatus = Schemas['MeetingStatus']
export type SummaryStatus = Schemas['SummaryStatus']
export type MeetingListItem = Schemas['MeetingListItem']
export type MeetingListResponse = Schemas['MeetingListResponse']
export type MeetingDetail = Schemas['MeetingDetailResponse']
export type SpeakerStats = Schemas['SpeakerStatsResponse']
export type Decision = Schemas['DecisionResponse']
export type ActionItem = Schemas['ActionItemResponse']
export type OutcomeSource = Schemas['OutcomeSourceResponse']
export type UploadResponse = Schemas['UploadResponse']
export type TranscriptionResponse = Schemas['TranscriptionResponse']
export type Utterance = Schemas['UtteranceResponse']
export type UtteranceListResponse = Schemas['UtteranceListResponse']
export type ChatRequest = Schemas['ChatRequest']
/** One cited transcript line: `label` ("S3") appears in the answer text as [S3]. */
export type Citation = Schemas['CitationOut']
export type ConversationListItem = Schemas['ConversationListItem']
export type ConversationListResponse = Schemas['ConversationListResponse']
export type ConversationDetail = Schemas['ConversationDetailResponse']
export type StoredMessage = Schemas['MessageOut']

/**
 * Where the backend is. Empty (the default): the same origin, as in development, where Vite proxies
 * /api and /health to it. Set VITE_API_BASE_URL at build time when the backend has its own domain.
 */
const BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
const API = `${BASE_URL}/api/v1`

// ── Errors ───────────────────────────────────────────────────────────────────────

export type ProblemDetails = {
  type?: string
  title: string
  status: number
  detail?: string
  errors?: { line?: number; reason: string }[]
}

export class ApiError extends Error {
  readonly problem: ProblemDetails

  constructor(problem: ProblemDetails) {
    super(problem.detail ?? problem.title)
    this.name = 'ApiError'
    this.problem = problem
  }
}

async function toApiError(response: Response): Promise<ApiError> {
  const contentType = response.headers.get('content-type') ?? ''
  if (contentType.includes('json')) {
    const body = (await response.json()) as Partial<ProblemDetails>
    return new ApiError({ title: response.statusText, ...body, status: response.status })
  }
  return new ApiError({ title: response.statusText || 'Request failed', status: response.status })
}

// ── The one function every call goes through ───────────────────────────────────────

type Query = Record<string, string | number | null | undefined>

type SendOptions = {
  method?: 'GET' | 'POST' | 'DELETE'
  query?: Query
  /** A plain object is sent as JSON; FormData as a multipart upload. */
  body?: object | FormData
  accept?: string
  signal?: AbortSignal
}

/** Calls the backend and returns the raw response, or throws ApiError for any non-2xx status. */
async function send(path: string, options: SendOptions = {}): Promise<Response> {
  const { method = 'GET', query, body, accept = 'application/json', signal } = options
  const headers: Record<string, string> = { Accept: accept }
  let payload: BodyInit | undefined
  if (body instanceof FormData) {
    payload = body // the browser sets the multipart Content-Type with its boundary
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }

  const response = await fetch(path + queryString(query), {
    method,
    headers,
    body: payload,
    signal,
  })
  if (!response.ok) {
    throw await toApiError(response)
  }
  return response
}

async function sendJson<T>(path: string, options?: SendOptions): Promise<T> {
  const response = await send(path, options)
  return (await response.json()) as T
}

function queryString(query: Query | undefined): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== null && value !== undefined && value !== '') params.set(key, String(value))
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

// ── Backend: health and meetings (docs/api.md, sections 1-4) ───────────────────────

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return sendJson(`${BASE_URL}/health`, { signal })
}

export type UploadInput = { file: File; title?: string; meetingDate?: string }

export function uploadMeeting(input: UploadInput): Promise<UploadResponse> {
  const form = new FormData()
  form.append('file', input.file)
  if (input.title?.trim()) form.append('title', input.title.trim())
  if (input.meetingDate) form.append('meeting_date', input.meetingDate)
  return sendJson(`${API}/meetings`, { method: 'POST', body: form })
}

/** Recording → draft transcript (docs/api.md, section 9). Nothing is stored. */
export function transcribeAudio(file: File): Promise<TranscriptionResponse> {
  const form = new FormData()
  form.append('file', file)
  return sendJson(`${API}/transcriptions`, { method: 'POST', body: form })
}

export type ListMeetingsInput = { q?: string; cursor?: string | null; limit?: number }

export function listMeetings(
  input: ListMeetingsInput = {},
  signal?: AbortSignal,
): Promise<MeetingListResponse> {
  return sendJson(`${API}/meetings`, { query: input, signal })
}

export function getMeeting(meetingId: string, signal?: AbortSignal): Promise<MeetingDetail> {
  return sendJson(`${API}/meetings/${encodeURIComponent(meetingId)}`, { signal })
}

/** (Re)write the summary in the background; returns the meeting with `summary_status: pending`. */
export function writeSummary(meetingId: string): Promise<MeetingDetail> {
  return sendJson(`${API}/meetings/${encodeURIComponent(meetingId)}/summary`, { method: 'POST' })
}

/** docs/api.md, section 4c: deletes the meeting and the conversations about only this meeting. */
export async function deleteMeeting(meetingId: string): Promise<void> {
  await send(`${API}/meetings/${encodeURIComponent(meetingId)}`, { method: 'DELETE' })
}

export type ListUtterancesInput = { fromSeq?: number; limit?: number; q?: string }

export function listUtterances(
  meetingId: string,
  input: ListUtterancesInput = {},
  signal?: AbortSignal,
): Promise<UtteranceListResponse> {
  return sendJson(`${API}/meetings/${encodeURIComponent(meetingId)}/utterances`, {
    query: { from_seq: input.fromSeq, limit: input.limit, q: input.q },
    signal,
  })
}

// ── Memory: saved conversations (docs/api.md, section 6) ─────────────────────────────

export type ListConversationsInput = {
  q?: string
  cursor?: string | null
  limit?: number
  /** Only chats about this meeting. */
  meeting_id?: string
}

export function listConversations(
  input: ListConversationsInput = {},
  signal?: AbortSignal,
): Promise<ConversationListResponse> {
  return sendJson(`${API}/conversations`, { query: input, signal })
}

export function getConversation(
  conversationId: string,
  signal?: AbortSignal,
): Promise<ConversationDetail> {
  return sendJson(`${API}/conversations/${encodeURIComponent(conversationId)}`, { signal })
}

export async function deleteConversation(conversationId: string): Promise<void> {
  await send(`${API}/conversations/${encodeURIComponent(conversationId)}`, { method: 'DELETE' })
}

// ── AI: ask a question, answer streamed over SSE (docs/api.md, section 5) ─────────────

export type Route = 'factual_qa' | 'speaker_specific' | 'summary' | 'decisions' | 'action_items'

export type ChatEvent =
  | {
      type: 'meta'
      /** The conversation this answer is saved in; send it back to ask a follow-up. */
      conversation_id: string
      route: Route
      filters: { speaker: string | null }
      standalone_question: string
      /** How many earlier messages the model was given (short-term memory). */
      history_used: number
    }
  | { type: 'token'; text: string }
  | { type: 'citations'; citations: Citation[] }
  | { type: 'done'; answered: boolean }
  | { type: 'error'; problem: ProblemDetails }

const CHAT_EVENTS = new Set(['meta', 'token', 'citations', 'done'])

/**
 * Ask a question; yields the answer's events as they arrive. Request errors (e.g. 422) throw
 * ApiError; a failure after streaming started arrives as an `error` event.
 */
export async function* askQuestion(
  request: ChatRequest,
  signal?: AbortSignal,
): AsyncGenerator<ChatEvent> {
  const response = await send(`${API}/chat`, {
    method: 'POST',
    body: request,
    accept: 'text/event-stream',
    signal,
  })
  if (!response.body) {
    throw new ApiError({ title: 'Empty response from the server', status: response.status })
  }

  const parse = createSseParser()
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  for (;;) {
    const { done, value } = await reader.read()
    if (done) return
    for (const message of parse(value)) {
      const data = JSON.parse(message.data) as object
      if (message.event === 'error') {
        yield { type: 'error', problem: data as ProblemDetails }
      } else if (CHAT_EVENTS.has(message.event)) {
        yield { type: message.event, ...data } as ChatEvent
      }
    }
  }
}
