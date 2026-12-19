/** A file Maestro already stores in its uploads or output folders. */
export interface ManagedMedia {
  filename: string
  path: string
  url: string
  fps?: number
  frame_count?: number
  duration_seconds?: number
  has_audio?: boolean
}

const managed = new WeakMap<File, ManagedMedia>()

export function markManagedFile(file: File, source: ManagedMedia): File {
  managed.set(file, source)
  return file
}

export function managedFile(file: File): ManagedMedia | undefined {
  return managed.get(file)
}
