import { ApiError } from '../api/client'

/** TanStack Query's default number of retries, kept for errors a retry can fix. */
const MAX_RETRIES = 3

/**
 * Retry network errors and server errors (5xx), never client errors (4xx): a missing meeting
 * stays missing, so retrying only delays the "not found" message by several seconds.
 */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  const clientError =
    error instanceof ApiError && error.problem.status >= 400 && error.problem.status < 500
  return !clientError && failureCount < MAX_RETRIES
}
