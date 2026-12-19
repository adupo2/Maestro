import { useEffect, useId, useState } from 'react'
import { createPortal } from 'react-dom'
import { Check, Images, Loader2, Music2, Search, X } from 'lucide-react'
import { fetchWorkspaces, getFileUrl, type ApiOutput } from '../../api/client'
import { useEditorDialog } from '../../editor/useEditorDialog'
import {
  ALL_OUTPUTS, UPLOADS_WORKSPACE, fetchLibraryPage, libraryAsset, libraryFile, libraryItemName, type LibraryMediaKind,
} from '../../lib/mediaLibrary'
import type { MediaLibraryReceivers } from './MediaLibraryButton'
import { VideoInputPreview } from './VideoInputPreview'

const KIND_LABELS = { image: 'Images', video: 'Videos', audio: 'Audio' }
type Source = 'uploads' | 'generated'
// Reopen on the source used last, until the page is reloaded.
let lastSource: Source = 'uploads'

const identity = (item: ApiOutput) => item.id || `${item.workspace}/${item.name}`
const pill = (active: boolean) => `min-h-9 rounded-lg px-3 text-xs font-medium ${active
  ? 'bg-accent-blue/15 text-accent-blue' : 'text-text-secondary hover:bg-bg-hover hover:text-text-primary'}`

function Preview({ item, selected }: { item: ApiOutput; selected: boolean }) {
  const url = getFileUrl(item.name, item.workspace)
  const fit = 'h-full w-full object-contain'
  if (item.type === 'audio') return <Music2 size={26} aria-hidden="true" />
  if (item.type === 'image') return <img src={url} alt="" loading="lazy" decoding="async" draggable={false} className={fit} />
  return selected
    ? <video src={url} autoPlay muted loop playsInline className={fit} />
    : <VideoInputPreview src={url} alt="" className={fit} />
}

export function MediaLibraryDialog({ destination, kinds, maxItems, onFile, onAsset, onFiles, onClose }: MediaLibraryReceivers & {
  destination: string
  kinds: LibraryMediaKind[]
  maxItems?: number
  onClose: () => void
}) {
  const id = useId()
  const [source, setSource] = useState<Source>(lastSource)
  const [kind, setKind] = useState(kinds[0])
  const [folder, setFolder] = useState(ALL_OUTPUTS)
  const [folders, setFolders] = useState<string[]>([])
  const [searchText, setSearchText] = useState('')
  const [search, setSearch] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<{ key: string; items: ApiOutput[]; cursor?: string; error?: string }>({ key: '', items: [] })
  const [loadingMore, setLoadingMore] = useState(false)
  const [selected, setSelected] = useState<ApiOutput[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const limit = onFiles ? maxItems ?? Infinity : 1
  const workspace = source === 'uploads' ? UPLOADS_WORKSPACE : folder
  const key = JSON.stringify([workspace, kind, search, attempt])
  const loading = result.key !== key
  const close = () => { if (!busy) onClose() }
  const dialog = useEditorDialog(true, close)

  useEffect(() => {
    let current = true
    void fetchWorkspaces().then(data => { if (current) setFolders(data.workspaces.map(item => item.name)) }).catch(() => {})
    return () => { current = false }
  }, [])
  useEffect(() => {
    const timer = setTimeout(() => setSearch(searchText.trim()), 250)
    return () => clearTimeout(timer)
  }, [searchText])
  useEffect(() => {
    let current = true
    fetchLibraryPage({ kind, workspace, search })
      .then(page => { if (current) setResult({ key, ...page }) })
      .catch(() => { if (current) setResult({ key, items: [], error: 'Could not load the library.' }) })
    return () => { current = false }
  }, [key, kind, workspace, search])

  const loadMore = async () => {
    setLoadingMore(true)
    setError('')
    try {
      const page = await fetchLibraryPage({ kind, workspace, search, cursor: result.cursor })
      // Ignore this page if the user changed the listing in the meantime.
      setResult(previous => previous.key === key
        ? { key, items: [...previous.items, ...page.items], cursor: page.cursor } : previous)
    } catch {
      setError('Could not load more files. Try again.')
    } finally {
      setLoadingMore(false)
    }
  }
  const isSelected = (item: ApiOutput) => selected.some(other => identity(other) === identity(item))
  const toggle = (item: ApiOutput) => {
    setError('')
    setSelected(previous => previous.some(other => identity(other) === identity(item))
      ? previous.filter(other => identity(other) !== identity(item))
      : limit === 1 ? [item] : previous.length < limit ? [...previous, item] : previous)
  }
  const use = async (items: ApiOutput[]) => {
    if (busy || !items.length) return
    setBusy(true)
    setError('')
    try {
      const [item] = items
      const accepted = onFiles
        ? await onFiles(await Promise.all(items.map(libraryFile)))
        : item.type !== 'image' && onAsset
          ? await onAsset(await libraryAsset(item))
          : await onFile?.(await libraryFile(item))
      if (accepted === false) throw new Error(`Could not add this file to ${destination}.`)
      onClose()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not use this file.')
      setBusy(false)
    }
  }

  return createPortal(
    <div ref={dialog}
      className="fixed inset-0 z-[260] flex h-[100dvh] items-center justify-center bg-black/70 p-2 backdrop-blur-sm sm:p-4"
      style={{ paddingTop: 'max(0.5rem, env(safe-area-inset-top))', paddingBottom: 'max(0.5rem, env(safe-area-inset-bottom))' }}
      onMouseDown={event => { if (event.target === event.currentTarget) close() }}
      onPointerDown={event => event.stopPropagation()}
      onClick={event => event.stopPropagation()}
      onKeyDown={event => event.stopPropagation()}>
      <section role="dialog" aria-modal="true" aria-labelledby={`${id}-title`}
        className="flex h-full max-h-[820px] w-full max-w-[960px] flex-col overflow-hidden rounded-2xl border border-border bg-bg-secondary shadow-2xl">
        <header className="flex shrink-0 items-center justify-between gap-3 border-b border-border px-4 py-3">
          <div className="flex min-w-0 items-center gap-3">
            <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-accent-blue/10 text-accent-blue"><Images size={17} /></span>
            <div className="min-w-0">
              <h2 id={`${id}-title`} className="text-sm font-semibold text-text-primary">Choose from library</h2>
              <p className="truncate text-[11px] text-text-muted">For {destination}</p>
            </div>
          </div>
          <button type="button" onClick={close} disabled={busy} aria-label="Close library"
            className="grid size-10 shrink-0 place-items-center rounded-lg text-text-muted hover:bg-bg-hover hover:text-text-primary disabled:opacity-40"><X size={17} /></button>
        </header>

        <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-border px-4 py-2">
          <div role="group" aria-label="Source" className="flex gap-1">
            {(['uploads', 'generated'] as const).map(value => <button key={value} type="button" aria-pressed={source === value}
              onClick={() => { lastSource = value; setSource(value) }} className={pill(source === value)}>
              {value === 'uploads' ? 'Uploaded' : 'Generated'}</button>)}
          </div>
          {kinds.length > 1 && <div role="group" aria-label="Media type" className="flex gap-1 border-l border-border pl-2">
            {kinds.map(value => <button key={value} type="button" aria-pressed={kind === value}
              onClick={() => setKind(value)} className={pill(kind === value)}>{KIND_LABELS[value]}</button>)}
          </div>}
          {source === 'generated' && folders.length > 1 && <select aria-label="Folder" value={folder}
            onChange={event => setFolder(event.target.value)}
            className="min-h-9 max-w-40 rounded-lg border border-border bg-bg-tertiary px-2 text-xs text-text-primary">
            <option value={ALL_OUTPUTS}>All folders</option>
            {folders.map(name => <option key={name} value={name}>{name}</option>)}
          </select>}
          <label className="flex min-h-9 min-w-40 flex-1 items-center gap-2 rounded-lg border border-border bg-bg-tertiary px-2.5 text-text-muted focus-within:border-accent-blue/60">
            <Search size={14} aria-hidden="true" />
            <input type="search" aria-label="Search library" value={searchText} onChange={event => setSearchText(event.target.value)}
              placeholder={source === 'uploads' ? 'Search by file name' : 'Search by name or prompt'}
              className="min-w-0 flex-1 bg-transparent text-base text-text-primary outline-none placeholder:text-text-muted sm:text-xs" />
          </label>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-3" aria-busy={loading}>
          {loading ? <p role="status" className="flex items-center justify-center gap-2 py-12 text-xs text-text-muted">
            <Loader2 size={15} className="animate-spin" /> Loading…</p>
            : result.error ? <div role="alert" className="py-12 text-center text-xs text-red-400">{result.error}
              <button type="button" onClick={() => setAttempt(value => value + 1)} className="ml-2 text-accent-blue">Try again</button></div>
            : <>
              {!result.items.length && !result.cursor && <p className="py-12 text-center text-xs text-text-muted">
                {search ? 'Nothing matches this search.' : `No ${source === 'uploads' ? 'uploaded' : 'generated'} ${KIND_LABELS[kind].toLowerCase()} yet.`}</p>}
              <div className="grid grid-cols-[repeat(auto-fill,minmax(130px,1fr))] gap-2">
                {result.items.map(item => {
                  const active = isSelected(item), name = libraryItemName(item)
                  return <button key={identity(item)} type="button" aria-pressed={active} aria-label={name} title={name} disabled={busy}
                    onClick={event => { if (limit > 1 || event.detail < 2) toggle(item) }}
                    onDoubleClick={() => { if (limit === 1) void use([item]) }}
                    className={`relative min-w-0 overflow-hidden rounded-xl border text-left focus-visible:outline-2 focus-visible:outline-accent-blue ${active ? 'border-accent-blue ring-1 ring-accent-blue' : 'border-border hover:border-border-light'}`}>
                    <span className="flex aspect-square items-center justify-center bg-bg-primary text-text-muted"><Preview item={item} selected={active} /></span>
                    <span className="block truncate px-2 py-1.5 text-[11px] text-text-secondary">{name}</span>
                    {active && <span className="absolute right-1.5 top-1.5 grid size-5 place-items-center rounded-full bg-accent-blue text-white"><Check size={12} /></span>}
                  </button>
                })}
              </div>
              {result.cursor && <div className="pt-3 text-center">
                <button type="button" onClick={() => void loadMore()} disabled={loadingMore}
                  className="min-h-9 rounded-lg border border-border px-4 text-xs text-text-secondary hover:bg-bg-hover disabled:opacity-50">
                  {loadingMore ? 'Loading…' : 'Load more'}</button>
              </div>}
            </>}
        </div>

        <footer className="flex shrink-0 flex-wrap items-center gap-2 border-t border-border px-4 py-3">
          <div className="min-w-0 flex-1">
            {error ? <p role="alert" className="text-xs text-red-400">{error}</p>
              : limit === 1 && selected[0]?.type === 'audio'
                ? <audio key={identity(selected[0])} src={getFileUrl(selected[0].name, selected[0].workspace)} controls className="h-9 w-full max-w-md" />
                : <p className="truncate text-xs text-text-muted">{limit === 1
                  ? selected[0] ? libraryItemName(selected[0]) : 'Select a file'
                  : `${selected.length} selected${Number.isFinite(limit) ? ` · up to ${limit}` : ''}`}</p>}
          </div>
          <button type="button" onClick={close} disabled={busy}
            className="min-h-10 rounded-lg border border-border px-3 text-xs font-medium text-text-secondary hover:bg-bg-hover disabled:opacity-40">Cancel</button>
          <button type="button" onClick={() => void use(selected)} disabled={busy || !selected.length}
            className="inline-flex min-h-10 items-center gap-1.5 rounded-lg bg-cta px-4 text-xs font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40">
            {busy && <Loader2 size={13} className="animate-spin" />}{busy ? 'Adding…' : selected.length > 1 ? `Use ${selected.length} files` : 'Use file'}</button>
        </footer>
      </section>
    </div>, document.body,
  )
}
