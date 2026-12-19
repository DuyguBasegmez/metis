import type { Point, Rect } from '../contracts'

// Hand-drawn paths as point lists in scene coordinates. A seeded wobble keeps a mark
// looking the same on every client and every replay.

export type Pt = [number, number]

function rng(seed: string) {
  let h = 2166136261
  for (let i = 0; i < seed.length; i++) h = Math.imul(h ^ seed.charCodeAt(i), 16777619)
  return () => {
    h = Math.imul(h ^ (h >>> 15), 2246822507)
    h = Math.imul(h ^ (h >>> 13), 3266489909)
    return ((h ^= h >>> 16) >>> 0) / 4294967296
  }
}

/** A loose pen circle around `r`, overshooting its start like a person would. */
export function circlePath(r: Rect, seed: string, pad = 6): Pt[] {
  const rand = rng(seed)
  const cx = r.x + r.width / 2
  const cy = r.y + r.height / 2
  const rx = r.width / 2 + pad + 4
  const ry = r.height / 2 + pad
  const start = -Math.PI * (0.55 + rand() * 0.2)
  const sweep = Math.PI * 2 * 1.08
  const pts: Pt[] = []
  const n = 48
  for (let i = 0; i <= n; i++) {
    const a = start + (sweep * i) / n
    const drift = 1 + (i / n) * 0.06 + (rand() - 0.5) * 0.03
    pts.push([cx + rx * drift * Math.cos(a), cy + ry * drift * Math.sin(a)])
  }
  return pts
}

/** A slightly wavy pen line under `r`. */
export function underlinePath(r: Rect, seed: string): Pt[] {
  const rand = rng(seed)
  const y = r.y + r.height + 3
  const n = 12
  const pts: Pt[] = []
  for (let i = 0; i <= n; i++) {
    pts.push([r.x - 2 + ((r.width + 4) * i) / n, y + (rand() - 0.5) * 2.2 + (i / n) * 1.5])
  }
  return pts
}

/** A pen box around `r`, corners slightly off. */
export function boxPath(r: Rect, seed: string, pad = 5): Pt[] {
  const rand = rng(seed)
  const j = () => (rand() - 0.5) * 3
  const x1 = r.x - pad, y1 = r.y - pad, x2 = r.x + r.width + pad, y2 = r.y + r.height + pad
  return [
    [x1 + j(), y1 + j()],
    [x2 + j(), y1 + j()],
    [x2 + j(), y2 + j()],
    [x1 + j(), y2 + j()],
    [x1 + j() + 2, y1 + j() + 1],
  ]
}

/** Closest point on the border of `r` to `p`, pushed `gap` units outwards. */
export function nearestOnRect(p: Point, r: Rect, gap = 8): Point {
  const cx = Math.max(r.x, Math.min(p.x, r.x + r.width))
  const cy = Math.max(r.y, Math.min(p.y, r.y + r.height))
  const dx = p.x - cx
  const dy = p.y - cy
  const d = Math.hypot(dx, dy) || 1
  return { x: cx + (dx / d) * gap, y: cy + (dy / d) * gap }
}

/** Arrow from `from` to `to` with a gentle bend (three points, scene coordinates). */
export function bentArrow(from: Point, to: Point, seed: string): Pt[] {
  const rand = rng(seed)
  const mx = (from.x + to.x) / 2
  const my = (from.y + to.y) / 2
  const dx = to.x - from.x
  const dy = to.y - from.y
  const bend = 0.05 + rand() * 0.04
  return [
    [from.x, from.y],
    [mx - dy * bend, my + dx * bend],
    [to.x, to.y],
  ]
}

/** Wraps text at word boundaries; keeps existing line breaks. */
export function wrapText(text: string, maxChars: number): string {
  return text
    .split('\n')
    .map((line) => {
      const out: string[] = []
      let cur = ''
      for (const word of line.split(/\s+/)) {
        if (!word) continue
        if (cur && (cur + ' ' + word).length > maxChars) {
          out.push(cur)
          cur = word
        } else cur = cur ? cur + ' ' + word : word
      }
      out.push(cur)
      return out.join('\n')
    })
    .join('\n')
}

/** Bounds of a point list → origin + points relative to it (Excalidraw linear element shape). */
export function toLinear(pts: Pt[]): { x: number; y: number; points: Pt[]; width: number; height: number } {
  const xs = pts.map((p) => p[0])
  const ys = pts.map((p) => p[1])
  const x = pts[0][0]
  const y = pts[0][1]
  return {
    x,
    y,
    points: pts.map(([px, py]) => [px - x, py - y]),
    width: Math.max(...xs) - Math.min(...xs),
    height: Math.max(...ys) - Math.min(...ys),
  }
}
