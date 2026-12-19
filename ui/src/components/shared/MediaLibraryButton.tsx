import { useState } from 'react'
import { Images } from 'lucide-react'
import type { WebMediaAsset } from '../../api/webMedia'
import type { LibraryMediaKind } from '../../lib/mediaLibrary'
import { MediaLibraryDialog } from './MediaLibraryDialog'

type Result = void | boolean | Promise<void | boolean>

export interface MediaLibraryReceivers {
  onFile?: (file: File) => Result
  /** Preferred for video and audio: hands over the stored path without a download. */
  onAsset?: (asset: WebMediaAsset) => Result
  /** Allows several files to be chosen at once. */
  onFiles?: (files: File[]) => Result
}

/** Place beside native uploads to reuse uploaded or generated media. */
export function MediaLibraryButton({ label, kinds, maxItems, className, disabled, ...receivers }: MediaLibraryReceivers & {
  label: string
  kinds: LibraryMediaKind[]
  maxItems?: number
  className?: string
  disabled?: boolean
}) {
  const [open, setOpen] = useState(false)
  const title = `Browse library for ${label}`
  return <>
    <button type="button" disabled={disabled} title={title} aria-label={title} aria-haspopup="dialog"
      onClick={event => { event.preventDefault(); event.stopPropagation(); setOpen(true) }}
      className={className || 'inline-grid size-9 shrink-0 place-items-center rounded-lg border border-border bg-bg-tertiary text-text-secondary hover:border-accent-blue/40 hover:text-accent-blue focus-visible:outline-2 focus-visible:outline-accent-blue disabled:opacity-40'}>
      <Images size={15} aria-hidden="true" />
    </button>
    {open && <MediaLibraryDialog {...receivers} destination={label} kinds={kinds} maxItems={maxItems} onClose={() => setOpen(false)} />}
  </>
}
