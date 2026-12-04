import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The packaged app serves the bundle and the API from the same origin, so the
// front-end always talks to relative paths. During `vite dev` these proxies
// forward to the local backend started by `python server/run.py --dev`.
const BACKEND = process.env.FLASHER_BACKEND ?? 'http://127.0.0.1:8765'

export default defineConfig({
  plugins: [react()],
  base: './',
  build: {
    outDir: 'dist',
    assetsInlineLimit: 4096,
  },
  server: {
    proxy: {
      '/api': { target: BACKEND, changeOrigin: true },
      '/ws': { target: BACKEND.replace(/^http/, 'ws'), ws: true },
    },
  },
})
