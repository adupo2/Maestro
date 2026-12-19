/** Remake (Replace People / Edit Anything) source-range rules. */

export const MAX_TRIM_DURATION = 345 / 24
export const MIN_TRIM_DURATION = 3.75

// The H3 limit is on the selected span, not on where it sits in the source:
// any 3.75–14.375 s window of a longer video is valid.
//   start / end: only that edge moves; it stops at the span limits rather
//                than dragging the other edge along.
//   move:        the whole range slides with its span unchanged.
//   restore:     repair a saved range, keeping its start where possible.
export type TrimEdit = 'start' | 'end' | 'move' | 'restore'

export function clampTrimRange(start: number, end: number, duration: number, edit: TrimEdit): { start: number; end: number } {
  const videoEnd = duration > 0 ? duration : Number.POSITIVE_INFINITY
  const minSpan = Math.min(MIN_TRIM_DURATION, duration > 0 ? duration : MIN_TRIM_DURATION)
  if (edit === 'start') {
    const fixedEnd = Math.min(videoEnd, Math.max(end, minSpan))
    const safeStart = Math.min(fixedEnd - minSpan, Math.max(start, 0, fixedEnd - MAX_TRIM_DURATION))
    return { start: safeStart, end: fixedEnd }
  }
  if (edit === 'end') {
    const fixedStart = Math.max(0, Math.min(start, videoEnd - minSpan))
    const safeEnd = Math.max(fixedStart + minSpan, Math.min(end, videoEnd, fixedStart + MAX_TRIM_DURATION))
    return { start: fixedStart, end: safeEnd }
  }
  if (edit === 'move') {
    const span = Math.max(minSpan, Math.min(end - start, MAX_TRIM_DURATION, videoEnd))
    const safeStart = Math.max(0, Math.min(start, videoEnd - span))
    return { start: safeStart, end: safeStart + span }
  }
  const safeStart = Math.max(0, Math.min(start, videoEnd - minSpan))
  const safeEnd = Math.max(safeStart + minSpan, Math.min(end, videoEnd, safeStart + MAX_TRIM_DURATION))
  return { start: safeStart, end: safeEnd }
}
