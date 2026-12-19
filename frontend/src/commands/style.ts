// A owns the look of AI drawings (SCOPE-v2.md 4.2): color names on the wire, hex here.
import { FONT_FAMILY } from '@excalidraw/excalidraw'
import type { HighlightCommand, WriteTextCommand } from '../contracts'

export type Color = NonNullable<WriteTextCommand['color']>
export type HighlightColor = NonNullable<HighlightCommand['color']>

export const COLORS: Record<Color, string> = {
  ink: '#1e1e1e',
  red: '#e03131',
  orange: '#f08c00',
  blue: '#1971c2',
  green: '#2f9e44',
  purple: '#7048e8',
}

export const HIGHLIGHTS: Record<HighlightColor, string> = {
  hl_yellow: '#ffd43b',
  hl_green: '#8ce99a',
  hl_pink: '#faa2c1',
}
export const HIGHLIGHT_OPACITY = 40

export type Severity = 'mistake' | 'unverified' | 'note'
export const SEVERITY_COLOR: Record<Severity, Color> = {
  mistake: 'red',
  unverified: 'orange',
  note: 'blue',
}

export const TEXT_SIZES = { s: 16, m: 20, l: 28 } as const
export const NOTE_FONT_SIZE = 16
export const HAND_FONT = FONT_FAMILY.Excalifont
export const PEN_WIDTH = 2

/**
 * Metrics the backend uses to wrap and place notes (SCOPE-v2.md 4.5). Measured in the browser:
 * Turkish prose averages 0.48 x font size per character, digits/math 0.6, so 0.6 is a safe bound.
 */
export const NOTE_CHAR_WIDTH = 0.6
export const NOTE_LINE_HEIGHT = 1.25
/** Characters per line that fit the 400-unit margin lane at NOTE_FONT_SIZE (used by the mock). */
export const NOTE_WRAP_CHARS = Math.floor(400 / (NOTE_FONT_SIZE * NOTE_CHAR_WIDTH))
