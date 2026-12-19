import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

// `/api` goes to the local backend by default. To develop against the deployed backend:
//   API_TARGET=https://group7.gdgoncampusyu.com npm run dev
const target = process.env.API_TARGET ?? 'http://localhost:8000'

// Excalidraw draws a freehand stroke `strokeWidth * 4.25` wide, so even its thinnest button (1) is a
// thick marker for handwriting. Halve the multiplier: the buttons ince / kalın / çok kalın draw as
// 0.5 / 1 / 2 would. Only freehand strokes use it; shapes, arrows and text are unchanged.
const PEN = /(strokeWidth\s*\*\s*)4\.25\b/g
const thinPen = (): Plugin => ({
  name: 'metis-thin-pen',
  transform(code, id) {
    if (!id.includes('@excalidraw') || !PEN.test(code)) return null
    PEN.lastIndex = 0
    return { code: code.replace(PEN, '$12.125'), map: null }
  },
})

// https://vite.dev/config/
// Dev only. Plain .ts modules hold live state: the zustand stores (threads, quizzes, store) and the
// SSE connection. Hot-swapping one makes a second copy while the open EventSource keeps feeding the
// old copy, so answers stream into a store the ask box no longer reads (the "drawings arrive, the text
// does not" bug). A change to a .ts module reloads the page instead; React components (.tsx) keep fast refresh.
function reloadOnStateModuleChange(): Plugin {
  return {
    name: 'metis-reload-on-state-module-change',
    apply: 'serve',
    handleHotUpdate({ file, server }) {
      if (/\/src\/.*\.ts$/.test(file.replace(/\\/g, '/')) && !file.endsWith('.d.ts')) {
        server.ws.send({ type: 'full-reload' })
        return []
      }
    },
  }
}

export default defineConfig({
  plugins: [react(), thinPen(), reloadOnStateModuleChange()],
  // dev pre-bundles Excalidraw, so the same rewrite has to run there too
  optimizeDeps: { rolldownOptions: { plugins: [thinPen()] } },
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
