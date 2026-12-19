import { convertToExcalidrawElements, ROUNDNESS } from '@excalidraw/excalidraw'
import type { ExcalidrawElement } from '@excalidraw/excalidraw/element/types'
import type { ExcalidrawElementSkeleton } from '@excalidraw/excalidraw/data/transform'
import type {
  AnnotateCommand,
  DrawDiagramCommand,
  HighlightCommand,
  Point,
  WriteTextCommand,
} from '../contracts'
import i18n from '../i18n'
import {
  bentArrow,
  boxPath,
  circlePath,
  nearestOnRect,
  toLinear,
  underlinePath,
  type Pt,
} from './geometry'
import {
  type Color,
  COLORS,
  HAND_FONT,
  HIGHLIGHT_OPACITY,
  HIGHLIGHTS,
  NOTE_FONT_SIZE,
  PEN_WIDTH,
  SEVERITY_COLOR,
  TEXT_SIZES,
} from './style'

/** How an element comes onto the canvas. */
export type Reveal = 'path' | 'text' | 'sweep' | 'fade'
export type Drawable = { element: ExcalidrawElement; reveal: Reveal }

function make(skeleton: Record<string, unknown>, command_id: string): ExcalidrawElement {
  const [el] = convertToExcalidrawElements(
    [{ ...skeleton, customData: { author: 'ai', command_id } } as unknown as ExcalidrawElementSkeleton],
    { regenerateIds: false },
  )
  return el
}

function penLine(id: string, pts: Pt[], color: Color, command_id: string): Drawable {
  return {
    reveal: 'path',
    element: make(
      {
        type: 'line',
        id,
        ...toLinear(pts),
        strokeColor: COLORS[color],
        strokeWidth: PEN_WIDTH,
        roughness: 0,
        roundness: { type: ROUNDNESS.PROPORTIONAL_RADIUS },
      },
      command_id,
    ),
  }
}

function arrow(id: string, pts: Pt[], color: Color, command_id: string): Drawable {
  return {
    reveal: 'path',
    element: make(
      {
        type: 'arrow',
        id,
        ...toLinear(pts),
        strokeColor: COLORS[color],
        strokeWidth: PEN_WIDTH,
        roughness: 1,
        roundness: { type: ROUNDNESS.PROPORTIONAL_RADIUS },
        startArrowhead: null,
        endArrowhead: 'arrow',
      },
      command_id,
    ),
  }
}

function text(id: string, at: Point, body: string, fontSize: number, color: Color, command_id: string): Drawable {
  return {
    reveal: 'text',
    element: make(
      { type: 'text', id, x: at.x, y: at.y, text: body, fontSize, fontFamily: HAND_FONT, strokeColor: COLORS[color] },
      command_id,
    ),
  }
}

export function buildHighlight(c: HighlightCommand): Drawable[] {
  const color = HIGHLIGHTS[c.color ?? 'hl_yellow']
  return c.rects.map((r, i) => ({
    reveal: 'sweep' as const,
    element: make(
      {
        type: 'rectangle',
        id: c.ids[i] ?? `${c.command_id}-${i}`,
        x: r.x - 1,
        y: r.y - 1,
        width: r.width + 2,
        height: r.height + 2,
        backgroundColor: color,
        fillStyle: 'solid',
        strokeColor: 'transparent',
        strokeWidth: 1,
        roughness: 0,
        roundness: null,
        opacity: HIGHLIGHT_OPACITY,
      },
      c.command_id,
    ),
  }))
}

export function buildAnnotate(c: AnnotateCommand): Drawable[] {
  const color = SEVERITY_COLOR[c.severity]
  const out: Drawable[] = []
  const path =
    c.kind === 'circle'
      ? circlePath(c.target, c.mark_id)
      : c.kind === 'underline'
        ? underlinePath(c.target, c.mark_id)
        : boxPath(c.target, c.mark_id)
  out.push(penLine(c.mark_id, path, color, c.command_id))

  if (c.severity === 'unverified') {
    out.push(
      text(`${c.mark_id}-label`, { x: c.target.x, y: c.target.y - 24 }, i18n.t('canvas.unverified'), 13, color, c.command_id),
    )
  }

  if (c.note) {
    // verbatim: the backend already wrapped the note for the margin lane (SCOPE-v2.md 4.5)
    const note = text(c.note.id, c.note.at, c.note.text, NOTE_FONT_SIZE, color, c.command_id)
    if (c.arrow_id) {
      // Excalidraw measured the text when building the element, so use its real box
      const el = note.element
      const box = { x: el.x, y: el.y, width: el.width, height: el.height }
      const targetCenter = { x: c.target.x + c.target.width / 2, y: c.target.y + c.target.height / 2 }
      const from = nearestOnRect(targetCenter, box, 6)
      const to = nearestOnRect(from, c.target, c.kind === 'underline' ? 4 : 12)
      out.push(arrow(c.arrow_id, bentArrow(from, to, c.arrow_id), color, c.command_id))
    }
    out.push(note)
  }
  return out
}

export function buildWriteText(c: WriteTextCommand): Drawable[] {
  return [text(c.id, c.at, c.text, TEXT_SIZES[c.size ?? 'm'], c.color ?? 'ink', c.command_id)]
}

/** Mermaid → hand-drawn shapes, top-left at `at`. Element ids are `${id}-${n}`. */
export async function buildDiagram(c: DrawDiagramCommand): Promise<Drawable[]> {
  const { parseMermaidToExcalidraw } = await import('@excalidraw/mermaid-to-excalidraw')
  const { elements: skeletons } = await parseMermaidToExcalidraw(c.mermaid)
  const converted = convertToExcalidrawElements(skeletons, { regenerateIds: true })
  const minX = Math.min(...converted.map((e) => e.x))
  const minY = Math.min(...converted.map((e) => e.y))
  // keep internal references (bound text, arrow bindings) valid by remapping ids consistently
  const idMap = new Map(converted.map((e, i) => [e.id, `${c.id}-${i}`]))
  const remap = (id: string | null | undefined) => (id ? (idMap.get(id) ?? id) : id)
  return converted.map((e) => {
    const el = {
      ...e,
      id: idMap.get(e.id)!,
      x: e.x - minX + c.at.x,
      y: e.y - minY + c.at.y,
      customData: { author: 'ai', command_id: c.command_id },
      strokeColor: e.strokeColor === '#1e1e1e' || e.strokeColor === '#000000' ? COLORS.ink : e.strokeColor,
      boundElements: e.boundElements?.map((b) => ({ ...b, id: remap(b.id)! })) ?? null,
    } as Record<string, unknown>
    if ('containerId' in e) el.containerId = remap(e.containerId as string | null)
    if ('startBinding' in e && e.startBinding) el.startBinding = { ...e.startBinding, elementId: remap(e.startBinding.elementId) }
    if ('endBinding' in e && e.endBinding) el.endBinding = { ...e.endBinding, elementId: remap(e.endBinding.elementId) }
    return { element: el as unknown as ExcalidrawElement, reveal: 'fade' as const }
  })
}
