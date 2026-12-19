import { useState } from 'react'
import { Link2 } from 'lucide-react'
import { webMediaFile, type WebMediaKind } from '../../api/webMedia'
import { useStore } from '../../stores/useStore'
import { MediaLibraryButton } from './MediaLibraryButton'
import { MediaUrlImportDialog, type WebMediaAction } from './MediaUrlImportDialog'

type FileReceiver = (file: File) => void | boolean | Promise<void | boolean>

type Props = {
  label?: string
  kind?: WebMediaKind
  className?: string
  disabled?: boolean
  workspace?: string
  actionLabel?: string
  secondaryAction?: WebMediaAction
  onCharacter?: WebMediaAction['applyCharacter']
  /** Set to false when the input has its own library button or media bin. */
  library?: boolean
} & (
  | { onFile: FileReceiver; onAsset?: never }
  | { onAsset: WebMediaAction['apply']; onFile?: never }
)

/** Place beside native uploads: choose from the library, or import from a URL. */
export function MediaUrlImportButton({
  label, kind = 'any', className, disabled, workspace, actionLabel = 'Use clip', secondaryAction, onFile, onAsset, onCharacter, library = true,
}: Props) {
  const [destinationWorkspace, setDestinationWorkspace] = useState<string | null>(null)
  const title = label ? 'Import ' + label + ' from URL' : 'Import from URL'

  return <span className="inline-flex shrink-0 items-center gap-1">
    {library && <MediaLibraryButton label={label || 'media'} kinds={kind === 'any' ? ['video', 'audio'] : [kind]}
      disabled={disabled} className={className} onFile={onFile} onAsset={onAsset} />}
    <button type="button" disabled={disabled} title={title} aria-label={title} aria-haspopup="dialog"
      onClick={event => {
        event.stopPropagation()
        setDestinationWorkspace(workspace || useStore.getState().activeWorkspace)
      }}
      className={className || 'inline-grid size-9 shrink-0 place-items-center rounded-lg border border-border bg-bg-tertiary text-text-secondary hover:border-accent-blue/40 hover:text-accent-blue focus-visible:outline-2 focus-visible:outline-accent-blue disabled:opacity-40'}>
      <Link2 size={15} aria-hidden="true" />
    </button>
    {destinationWorkspace && <MediaUrlImportDialog workspace={destinationWorkspace} kind={kind} destination={label}
      action={{ label: actionLabel, applyCharacter: onCharacter, apply: async asset => {
        if (onFile) return onFile(await webMediaFile(asset))
        return onAsset?.(asset)
      } }}
      secondaryAction={secondaryAction}
      onClose={() => setDestinationWorkspace(null)}
    />}
  </span>
}
