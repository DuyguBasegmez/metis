import { useEffect, useState } from 'react'
import { Canvas } from './canvas/Canvas'
import { ChatPanel } from './chat/ChatPanel'
import { getHealth } from './api/client'

export default function App() {
  const [backendOk, setBackendOk] = useState<boolean | null>(null)

  useEffect(() => {
    getHealth()
      .then(() => setBackendOk(true))
      .catch(() => setBackendOk(false))
  }, [])

  return (
    <div className="app">
      <div className="canvas-pane">
        <Canvas />
      </div>
      <aside className="side-pane">
        <h2 style={{ margin: 0 }}>Metis</h2>
        <small>
          Backend: {backendOk === null ? 'checking…' : backendOk ? 'connected' : 'unreachable'}
        </small>
        <ChatPanel />
      </aside>
    </div>
  )
}
