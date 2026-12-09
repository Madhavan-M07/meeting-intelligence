/** TanStack Query hooks for meetings. Components use these, never the API client directly. */

import {
  queryOptions,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'

import {
  deleteMeeting,
  getMeeting,
  listMeetings,
  transcribeAudio,
  uploadMeeting,
  writeSummary,
  type MeetingDetail,
  type MeetingListItem,
  type UploadInput,
} from '../../api/client'

/** docs/api.md, section 1: the UI polls every 2 s while a meeting is processing (or its summary
 * is being written). */
export const PROCESSING_POLL_MS = 2_000
const PAGE_SIZE = 20
/** The dashboard stats read one page of this size (the API maximum). */
const STATS_SAMPLE_SIZE = 200

const meetingKeys = {
  all: ['meetings'] as const,
  list: (query: string) => ['meetings', 'list', query] as const,
  /** One large page shared by the dashboard stats and the sidebar's recent list. */
  overview: ['meetings', 'overview'] as const,
  detail: (id: string) => ['meetings', 'detail', id] as const,
}

type Progress = Pick<MeetingListItem, 'status' | 'summary_status'>

/** Still changing on the server: indexing, or the summary being written after it. */
export function inProgress(meeting: Progress): boolean {
  return (
    meeting.status === 'processing' ||
    (meeting.status === 'ready' && meeting.summary_status === 'pending')
  )
}

function anyProcessing(items: MeetingListItem[]): boolean {
  return items.some(inProgress)
}

/** Newest first, filtered by title, loaded page by page; polls while any meeting is processing. */
export function useMeetingList(query: string) {
  return useInfiniteQuery({
    queryKey: meetingKeys.list(query),
    queryFn: ({ pageParam, signal }) =>
      listMeetings({ q: query, cursor: pageParam, limit: PAGE_SIZE }, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
    refetchInterval: (result) =>
      anyProcessing(result.state.data?.pages.flatMap((page) => page.items) ?? [])
        ? PROCESSING_POLL_MS
        : false,
  })
}

export type MeetingStats = {
  total: number
  /** True when there are more meetings than one page holds, so `total` is a lower bound. */
  more: boolean
  ready: number
  processing: number
  failed: number
  totalSeconds: number
  speakers: number
}

export function summarize(items: MeetingListItem[], more: boolean): MeetingStats {
  return {
    total: items.length,
    more,
    ready: items.filter((m) => m.status === 'ready').length,
    processing: items.filter((m) => m.status === 'processing').length,
    failed: items.filter((m) => m.status === 'failed').length,
    totalSeconds: items.reduce((sum, m) => sum + (m.duration_s ?? 0), 0),
    speakers: new Set(items.flatMap((m) => m.speakers.map((name) => name.toLowerCase()))).size,
  }
}

const overviewQuery = queryOptions({
  queryKey: meetingKeys.overview,
  queryFn: ({ signal }) => listMeetings({ limit: STATS_SAMPLE_SIZE }, signal),
  refetchInterval: (result) =>
    anyProcessing(result.state.data?.items ?? []) ? PROCESSING_POLL_MS : false,
})

export function useMeetingStats() {
  return useQuery({
    ...overviewQuery,
    select: (page) => summarize(page.items, page.next_cursor !== null),
  })
}

/** The newest meetings (same request as the stats, so no extra call). */
export function useRecentMeetings(count: number) {
  return useQuery({ ...overviewQuery, select: (page) => page.items.slice(0, count) })
}

export type Person = { name: string; meetings: { id: string; title: string }[] }

/** Everyone who spoke, with the meetings they were in; most meetings first. */
export function people(items: MeetingListItem[]): Person[] {
  const byName = new Map<string, Person>()
  for (const meeting of items) {
    for (const name of meeting.speakers) {
      const key = name.toLowerCase()
      const person = byName.get(key) ?? { name, meetings: [] }
      person.meetings.push({ id: meeting.id, title: meeting.title })
      byName.set(key, person)
    }
  }
  return [...byName.values()].sort(
    (a, b) => b.meetings.length - a.meetings.length || a.name.localeCompare(b.name),
  )
}

/** People across the workspace (same request as the stats, so no extra call). */
export function usePeople() {
  return useQuery({ ...overviewQuery, select: (page) => people(page.items) })
}

/** One meeting; polls while it is processing or its summary is being written. */
export function useMeeting(meetingId: string) {
  return useQuery({
    queryKey: meetingKeys.detail(meetingId),
    queryFn: ({ signal }) => getMeeting(meetingId, signal),
    refetchInterval: (result) =>
      result.state.data && inProgress(result.state.data) ? PROCESSING_POLL_MS : false,
  })
}

/** Ask the server to write the summary again (after it failed). */
export function useWriteSummary(meetingId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => writeSummary(meetingId),
    onSuccess: (meeting: MeetingDetail) => {
      // Shows "pending" at once; polling then follows the meeting until the summary is written.
      queryClient.setQueryData(meetingKeys.detail(meetingId), meeting)
      return queryClient.invalidateQueries({ queryKey: meetingKeys.all })
    },
  })
}

/** Delete a meeting. Its saved chats go too, so every cached list (meetings, conversations) is
 * refreshed; the deleted meeting's own entry is dropped first so it is not fetched again. */
export function useDeleteMeeting(meetingId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => deleteMeeting(meetingId),
    onSuccess: async () => {
      await queryClient.cancelQueries({ queryKey: meetingKeys.detail(meetingId) })
      queryClient.removeQueries({ queryKey: meetingKeys.detail(meetingId) })
      return queryClient.invalidateQueries()
    },
  })
}

/** Recording → draft transcript. Nothing is stored, so no cache needs refreshing. */
export function useTranscribeAudio() {
  return useMutation({ mutationFn: (file: File) => transcribeAudio(file) })
}

export function useUploadMeeting() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: UploadInput) => uploadMeeting(input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: meetingKeys.all }),
  })
}
