/** TanStack Query hooks for saved conversations (episodic memory). */

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { deleteConversation, getConversation, listConversations } from '../../api/client'

const PAGE_SIZE = 30

export const conversationKeys = {
  all: ['conversations'] as const,
  list: (query: string) => ['conversations', 'list', query] as const,
  detail: (id: string) => ['conversations', 'detail', id] as const,
  forMeeting: (meetingId: string) => ['conversations', 'meeting', meetingId] as const,
}

/** How many earlier chats about one meeting are offered. */
const MEETING_CHATS_SHOWN = 20

/** Most recently active first, filtered by title, page by page. */
export function useConversationList(query: string) {
  return useInfiniteQuery({
    queryKey: conversationKeys.list(query),
    queryFn: ({ pageParam, signal }) =>
      listConversations({ q: query, cursor: pageParam, limit: PAGE_SIZE }, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
  })
}

/** One conversation with its messages; `id` null = nothing selected. */
export function useConversation(id: string | null) {
  return useQuery({
    queryKey: conversationKeys.detail(id ?? ''),
    queryFn: ({ signal }) => getConversation(id ?? '', signal),
    enabled: id !== null,
  })
}

/** The latest saved chats about one meeting (refreshed after every answer). */
export function useMeetingConversations(meetingId: string) {
  return useQuery({
    queryKey: conversationKeys.forMeeting(meetingId),
    queryFn: ({ signal }) =>
      listConversations({ meeting_id: meetingId, limit: MEETING_CHATS_SHOWN }, signal),
  })
}

export function useDeleteConversation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => deleteConversation(id),
    onSuccess: (_, id) => {
      queryClient.removeQueries({ queryKey: conversationKeys.detail(id) })
      return queryClient.invalidateQueries({ queryKey: conversationKeys.all })
    },
  })
}
