import { describe, expect, it } from 'vitest'

import { ApiError } from '../api/client'
import { shouldRetry } from './queryRetry'

const problem = (status: number) => new ApiError({ title: 'x', status })

describe('shouldRetry', () => {
  it('does not retry client errors such as 404', () => {
    expect(shouldRetry(0, problem(404))).toBe(false)
    expect(shouldRetry(0, problem(422))).toBe(false)
  })

  it('retries server and network errors up to three times', () => {
    expect(shouldRetry(0, problem(503))).toBe(true)
    expect(shouldRetry(2, new TypeError('Failed to fetch'))).toBe(true)
    expect(shouldRetry(3, problem(500))).toBe(false)
  })
})
