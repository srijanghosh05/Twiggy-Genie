/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev: the backend runs on :8000; proxying keeps the browser on one origin (no CORS).
// Production: set VITE_API_URL to the API's origin at build time.
const backend = 'http://localhost:8000'
const proxied = ['/api', '/auth', '/restaurants', '/cart', '/orders', '/health']

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: Object.fromEntries(proxied.map((p) => [p, { target: backend, changeOrigin: true }])),
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    restoreMocks: true,
  },
})
