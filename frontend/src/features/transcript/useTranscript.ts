import { useInfiniteQuery } from '@tanstack/react-query'
import { useEffect } from 'react'

import { listUtterances } from '../../api/client'

/** The API maximum page size; a typical meeting (a few hundred lines) loads in 1–3 requests. */
const PAGE_SIZE = 200

/**
 * The whole transcript, loaded page after page in the background. With every line in memory,
 * search and jump-to-line work instantly in the browser.
 */
export function useTranscript(meetingId: string) {
  const query = useInfiniteQuery({
    queryKey: ['meetings', 'utterances', meetingId],
    queryFn: ({ pageParam, signal }) =>
      listUtterances(meetingId, { fromSeq: pageParam ?? undefined, limit: PAGE_SIZE }, signal),
    initialPageParam: null as number | null,
    getNextPageParam: (page) => (page.next_cursor === null ? undefined : Number(page.next_cursor)),
    staleTime: Infinity, // transcripts never change after upload
  })

  const { hasNextPage, isFetchingNextPage, isError, fetchNextPage } = query
  useEffect(() => {
    if (hasNextPage && !isFetchingNextPage && !isError) void fetchNextPage()
  }, [hasNextPage, isFetchingNextPage, isError, fetchNextPage])

  return {
    utterances: query.data?.pages.flatMap((page) => page.items) ?? [],
    isPending: query.isPending,
    isLoadingMore: query.hasNextPage,
    error: query.error,
    retry: () => void (query.data ? query.fetchNextPage() : query.refetch()),
  }
}
