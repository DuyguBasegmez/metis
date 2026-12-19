import type { ExcalidrawImperativeAPI } from '@excalidraw/excalidraw/types'

// One canvas per app, so the editor API is a module-level singleton that any module
// (scene loading, command player, viewport capture) can reach without prop drilling.
//
// React StrictMode mounts the canvas twice in dev, so the first API we receive can belong
// to an instance that is already gone. Always hand out the LATEST api, never a stored one.
let api: ExcalidrawImperativeAPI | null = null
let resolveReady: () => void
const ready = new Promise<void>((r) => (resolveReady = r))

export function setExcalidrawApi(a: ExcalidrawImperativeAPI) {
  api = a
  resolveReady()
}

/** The editor API, or null before the canvas has mounted. */
export function getExcalidrawApi(): ExcalidrawImperativeAPI | null {
  return api
}

/** Resolves with the current editor API once the canvas has mounted and settled. */
export async function whenExcalidrawReady(): Promise<ExcalidrawImperativeAPI> {
  await ready
  // let a StrictMode remount and Excalidraw's own initial scene load finish first
  await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)))
  return api!
}
