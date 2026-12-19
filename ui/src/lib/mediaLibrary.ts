import { fetchOutputs, getFileUrl, getUploadUrl, probeEditorMedia, uploadAudio, type ApiOutput } from '../api/client'
import type { WebMediaAsset } from '../api/webMedia'
import { markManagedFile, type ManagedMedia } from './managedMedia'

export type LibraryMediaKind = 'image' | 'video' | 'audio'
export const UPLOADS_WORKSPACE = '__uploads__'
export const ALL_OUTPUTS = '__all__'

const PAGE_SIZE = 60
const FILTERS = { image: 'images', video: 'videos', audio: 'audio' } as const
const MIME: Record<string, string> = {
  png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp', bmp: 'image/bmp',
  mp4: 'video/mp4', m4v: 'video/mp4', webm: 'video/webm', mkv: 'video/x-matroska', mov: 'video/quicktime', avi: 'video/x-msvideo',
  wav: 'audio/wav', mp3: 'audio/mpeg', flac: 'audio/flac', ogg: 'audio/ogg', m4a: 'audio/mp4',
}
const extension = (name: string) => name.split('.').pop()?.toLowerCase() || ''

export async function fetchLibraryPage(options: {
  kind: LibraryMediaKind; workspace: string; search: string; cursor?: string
}) {
  const page = await fetchOutputs(PAGE_SIZE, 0, {
    workspace: options.workspace, mediaFilter: FILTERS[options.kind], search: options.search, cursor: options.cursor,
  })
  // The gallery lists GIFs as videos, but video inputs do not accept them.
  return { items: page.outputs.filter(item => extension(item.name) !== 'gif'), cursor: page.next_cursor || undefined }
}

export function libraryItemName(item: ApiOutput) {
  return item.original_filename || item.name
}

/** Describe a library file where it already is, without downloading it. */
async function inspect(item: ApiOutput): Promise<ManagedMedia & { width: number; height: number }> {
  const uploaded = item.workspace === UPLOADS_WORKSPACE
  const workspace = uploaded ? undefined : item.workspace
  const probe = await probeEditorMedia({
    name: item.name, path: item.path, origin: uploaded ? 'upload' : 'output', workspace,
  }, workspace)
  return {
    filename: item.name, path: probe.path, url: uploaded ? getUploadUrl(item.name) : getFileUrl(item.name, workspace),
    width: probe.width, height: probe.height,
    ...(item.type === 'image' ? {} : {
      fps: probe.fps || undefined, frame_count: probe.fps ? Math.round(probe.duration * probe.fps) : undefined,
      duration_seconds: probe.duration, has_audio: probe.has_audio,
    }),
  }
}

/** Give a File to inputs that read media in the browser. The upload helpers
 * recognize it and reuse the stored file instead of saving another copy. */
export async function libraryFile(item: ApiOutput): Promise<File> {
  const [source, response] = await Promise.all([
    inspect(item), fetch(getFileUrl(item.name, item.workspace)),
  ])
  if (!response.ok) throw new Error(`Could not read this file (${response.status}).`)
  const blob = await response.blob()
  const type = blob.type.startsWith(`${item.type}/`) ? blob.type : MIME[extension(item.name)] || blob.type
  return markManagedFile(new File([blob], item.name, { type }), source)
}

/** Give a server path to inputs that also accept imported clips. */
export async function libraryAsset(item: ApiOutput): Promise<WebMediaAsset> {
  let source = await inspect(item)
  // Audio readers need WAV, FLAC or OGG; the upload route converts the rest.
  if (item.type === 'audio' && !['wav', 'flac', 'ogg'].includes(extension(item.name))) {
    const converted = await uploadAudio(await libraryFile(item))
    source = { ...source, filename: converted.filename, path: converted.path, url: converted.url }
  }
  return {
    id: item.id || `${item.workspace}/${item.name}`, name: source.filename, type: item.type,
    origin: item.workspace === UPLOADS_WORKSPACE ? 'upload' : 'output', workspace: item.workspace,
    path: source.path, source_path: source.path, url: source.url,
    duration: source.duration_seconds || 0, width: source.width, height: source.height,
    fps: source.fps || 0, has_audio: Boolean(source.has_audio),
  }
}
