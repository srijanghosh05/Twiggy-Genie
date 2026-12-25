/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev: the backend runs on :8000; proxying keeps the browser on one origin (no CORS).
// Production: set VITE_API_URL to the API's origin at build time.
const backend = process.env.BACKEND_URL ?? 'http://localhost:8000' // override for a second stack (e2e)
// Same list as API_PREFIXES in src/lib/routes.ts (routes.test.ts checks). Not imported from there:
// importing app source into this config breaks Vitest's test collection.
const proxied = ['/api', '/auth', '/restaurants', '/cart', '/orders', '/health', '/mcp']

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // Playwright writes traces/screenshots under e2e/; reloading on those would kill a live turn.
    watch: { ignored: ['**/e2e/**'] },
    proxy: Object.fromEntries(proxied.map((p) => [p, { target: backend, changeOrigin: true }])),
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    restoreMocks: true,
  },
})
