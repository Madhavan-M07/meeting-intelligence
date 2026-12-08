import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// Testing Library only unmounts automatically when Vitest globals are on; they are off here.
afterEach(() => {
  cleanup()
})

// jsdom does not implement scrolling; the transcript calls this to jump to a cited line.
Element.prototype.scrollIntoView = function scrollIntoView() {}
