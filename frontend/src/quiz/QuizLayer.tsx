import { useEffect, useRef } from 'react'
import { sceneToPane, useCamera } from '../canvas/camera'
import { QuizCard } from './QuizCard'
import { useQuizzes } from './quizzes'

/** Quiz cards pinned to the canvas and sized with the zoom, like the page they sit on. */
export function QuizLayer() {
  const cam = useCamera()
  const cards = useQuizzes((s) => s.cards)
  const order = useQuizzes((s) => s.order)
  const layerRef = useRef<HTMLDivElement>(null)

  // The cards sit on the canvas, so the wheel scrolls and zooms the canvas over them too.
  useEffect(() => {
    const layer = layerRef.current
    if (!layer) return
    function onWheel(e: WheelEvent) {
      const canvas = document.querySelector<HTMLCanvasElement>('.excalidraw canvas.interactive')
      if (!canvas) return
      e.preventDefault()
      canvas.dispatchEvent(
        new WheelEvent('wheel', {
          deltaX: e.deltaX, deltaY: e.deltaY, deltaMode: e.deltaMode, clientX: e.clientX, clientY: e.clientY,
          ctrlKey: e.ctrlKey, metaKey: e.metaKey, shiftKey: e.shiftKey, bubbles: true, cancelable: true,
        }),
      )
    }
    layer.addEventListener('wheel', onWheel, { passive: false })
    return () => layer.removeEventListener('wheel', onWheel)
  }, [])

  return (
    <div className="quiz-layer" ref={layerRef}>
      {order.map((id) => {
        const card = cards[id]
        if (!card) return null
        const p = sceneToPane(card.anchor, cam)
        return <QuizCard key={id} card={card} left={p.x} top={p.y} scale={cam.zoom} />
      })}
    </div>
  )
}
