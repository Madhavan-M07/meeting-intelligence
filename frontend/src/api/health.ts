import { apiGet } from './client'

// Hand-written until API types are generated from the backend's OpenAPI spec (milestone 4).
export type HealthResponse = { status: 'ok' }

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiGet<HealthResponse>('/health', { signal })
}
