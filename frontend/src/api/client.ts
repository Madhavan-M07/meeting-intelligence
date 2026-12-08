/**
 * The only module that calls `fetch`. Every backend call goes through `apiGet` / future helpers,
 * so error handling (RFC 9457 problem details) lives in one place.
 */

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
    super(problem.title)
    this.name = 'ApiError'
    this.problem = problem
  }
}

async function toApiError(response: Response): Promise<ApiError> {
  const contentType = response.headers.get('content-type') ?? ''
  if (contentType.includes('json')) {
    const body = (await response.json()) as Partial<ProblemDetails>
    return new ApiError({
      title: body.title ?? response.statusText,
      status: response.status,
      ...body,
    })
  }
  return new ApiError({ title: response.statusText || 'Request failed', status: response.status })
}

export async function apiGet<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { Accept: 'application/json', ...init?.headers },
  })
  if (!response.ok) {
    throw await toApiError(response)
  }
  return (await response.json()) as T
}
