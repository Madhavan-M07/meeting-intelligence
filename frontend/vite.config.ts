import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// In Docker the backend is reachable as http://backend:8000; locally as localhost.
const backendUrl = process.env.VITE_PROXY_TARGET ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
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
