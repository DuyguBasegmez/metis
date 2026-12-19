import { create } from 'zustand'
import type { Point } from '../contracts'

// Excalidraw's camera (scroll + zoom), mirrored so HTML overlays can follow pan and zoom.
type Camera = {
  scrollX: number
  scrollY: number
  zoom: number
  /** last pointer position on the canvas, in scene coordinates */
  pointer: Point | null
  set: (scrollX: number, scrollY: number, zoom: number) => void
  setPointer: (p: Point) => void
}

export const useCamera = create<Camera>((set) => ({
  scrollX: 0,
  scrollY: 0,
  zoom: 1,
  pointer: null,
  set: (scrollX, scrollY, zoom) => set({ scrollX, scrollY, zoom }),
  setPointer: (pointer) => set({ pointer }),
}))

/** Scene point → pixel position inside the canvas pane. */
export function sceneToPane(p: Point, cam: { scrollX: number; scrollY: number; zoom: number }): Point {
  return { x: (p.x + cam.scrollX) * cam.zoom, y: (p.y + cam.scrollY) * cam.zoom }
}

/** Pixel position inside the canvas pane → scene point. */
export function paneToScene(p: Point, cam: { scrollX: number; scrollY: number; zoom: number }): Point {
  return { x: p.x / cam.zoom - cam.scrollX, y: p.y / cam.zoom - cam.scrollY }
}
