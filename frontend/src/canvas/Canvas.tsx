import { Excalidraw } from '@excalidraw/excalidraw'
import '@excalidraw/excalidraw/index.css'

// Owner: A. PDF pages (locked images), user ink and AI commands all live on this one canvas.
// Coordinate rules: SCOPE-v2.md section 4.1.
export function Canvas() {
  return (
    <div style={{ position: 'absolute', inset: 0 }}>
      <Excalidraw />
    </div>
  )
}
