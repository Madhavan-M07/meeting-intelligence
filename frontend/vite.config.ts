import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// In Docker the backend is reachable as http://backend:8000; locally as localhost.
const backendUrl = process.env.VITE_PROXY_TARGET ?? 'http://localhost:8000'
// Docker on Windows/macOS does not pass file-change events into the container, so the dev
// server would keep serving old code. There it checks files for changes on a timer instead.
const usePolling = process.env.VITE_USE_POLLING === 'true'
const POLL_INTERVAL_MS = 300

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    watch: usePolling ? { usePolling: true, interval: POLL_INTERVAL_MS } : undefined,
    proxy: {
      '/api': backendUrl,
      '/health': backendUrl,
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
  },
})
