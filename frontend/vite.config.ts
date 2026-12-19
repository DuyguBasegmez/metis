import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// `/api` goes to the local backend by default. To develop against the deployed backend:
//   API_TARGET=https://group7.gdgoncampusyu.com npm run dev
const target = process.env.API_TARGET ?? 'http://localhost:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target,
        changeOrigin: true,
        secure: true,
        // changeOrigin rewrites Host to the target, so the browser's Origin (localhost) would fail the
        // backend's same-origin check. The dev proxy is local, so drop Origin here; production is unaffected.
        configure: (proxy) => proxy.on('proxyReq', (req) => req.removeHeader('origin')),
      },
    },
  },
})
