import { ApiError } from '../api/client'

export type ErrorText = { title: string; detail?: string }

/** A short, human message for anything a request can throw. */
export function describeError(error: unknown): ErrorText {
  if (error instanceof ApiError) {
    const { status, title, detail } = error.problem
    if (status === 404) return { title: 'Not found', detail: detail ?? 'It may have been removed.' }
    if (status === 429)
      return { title: 'Too many requests', detail: 'Wait a moment, then try again.' }
    if (status === 502 || status === 503) {
      return {
        title: 'The AI model is not reachable right now',
        detail: detail ?? 'Check that Gemini or the local model is running, then try again.',
      }
    }
    return { title, detail }
  }
  if (error instanceof DOMException && error.name === 'AbortError') {
    return { title: 'Stopped' }
  }
  if (error instanceof TypeError) {
    // fetch throws TypeError when the server cannot be reached at all.
    return { title: 'Cannot reach the server', detail: 'Check that the backend is running.' }
  }
  return {
    title: 'Something went wrong',
    detail: error instanceof Error ? error.message : undefined,
  }
}
