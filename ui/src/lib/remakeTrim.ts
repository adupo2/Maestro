/** Remake (Replace People / Edit Anything) source-range rules. */

/** One native H3 pass: the shot limit of the frame-based Remake recipes. */
export const MAX_TRIM_DURATION = 345 / 24
/** BFS Aligned Swap continues in passes; one hour, as for Viggle Animate. */
export const BFS_MAX_TRIM_DURATION = 3600
export const MIN_TRIM_DURATION = 3.75

/** Longest source span the selected Remake recipe can generate. */
export function remakeMaxSpan(aligned: boolean): number {
  return aligned ? BFS_MAX_TRIM_DURATION : MAX_TRIM_DURATION
}

// The limit is on the selected span, not on where it sits in the source:
// any span of 3.75 s up to maxSpan of a longer video is valid.
//   start / end: only that edge moves; it stops at the span limits rather
//                than dragging the other edge along.
//   move:        the whole range slides with its span unchanged.
//   restore:     repair a saved range, keeping its start where possible.
export type TrimEdit = 'start' | 'end' | 'move' | 'restore'

export function clampTrimRange(
  start: number, end: number, duration: number, edit: TrimEdit, maxSpan: number = MAX_TRIM_DURATION,
): { start: number; end: number } {
  const videoEnd = duration > 0 ? duration : Number.POSITIVE_INFINITY
  const minSpan = Math.min(MIN_TRIM_DURATION, duration > 0 ? duration : MIN_TRIM_DURATION)
  if (edit === 'start') {
    const fixedEnd = Math.min(videoEnd, Math.max(end, minSpan))
    const safeStart = Math.min(fixedEnd - minSpan, Math.max(start, 0, fixedEnd - maxSpan))
    return { start: safeStart, end: fixedEnd }
  }
  if (edit === 'end') {
    const fixedStart = Math.max(0, Math.min(start, videoEnd - minSpan))
    const safeEnd = Math.max(fixedStart + minSpan, Math.min(end, videoEnd, fixedStart + maxSpan))
    return { start: fixedStart, end: safeEnd }
  }
  if (edit === 'move') {
    const span = Math.max(minSpan, Math.min(end - start, maxSpan, videoEnd))
    const safeStart = Math.max(0, Math.min(start, videoEnd - span))
    return { start: safeStart, end: safeStart + span }
  }
  const safeStart = Math.max(0, Math.min(start, videoEnd - minSpan))
  const safeEnd = Math.max(safeStart + minSpan, Math.min(end, videoEnd, safeStart + maxSpan))
  return { start: safeStart, end: safeEnd }
}
