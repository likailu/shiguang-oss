import { openDB, type DBSchema } from 'idb'
import type { Snapshot, Upload } from '../src/data/types.ts'
import { demo } from '../src/data/seed.ts'

interface Schema extends DBSchema {
  space: { key: string; value: Snapshot }
  files: { key: string; value: Blob }
}
export interface Repository {
  load(): Promise<Snapshot>
  save(data: Snapshot, uploads?: Upload[]): Promise<void>
  file(id: string): Promise<Blob>
}
const connection = openDB<Schema>('shiguang-personal', 1, {
  upgrade(db) {
    db.createObjectStore('space')
    db.createObjectStore('files')
  },
})
export class Conflict extends Error {}
export const legacyRepository: Repository = {
  async load() {
    const tx = (await connection).transaction('space', 'readwrite')
    let data = await tx.store.get('local')
    if (!data) {
      data = demo()
      await tx.store.add(data, 'local')
    }
    await tx.done
    return data
  },
  async save(data, uploads = []) {
    // Commit the snapshot and its blobs together. A stale tab cannot overwrite a newer revision.
    const tx = (await connection).transaction(['space', 'files'], 'readwrite')
    const space = tx.objectStore('space'),
      files = tx.objectStore('files')
    const previous = await space.get('local')
    if (!previous || previous.revision !== data.revision) throw new Conflict()
    const ids = new Set(data.entries.flatMap((e) => e.files.map((f) => f.id)))
    const removed = previous.entries.flatMap((e) => e.files.filter((f) => !ids.has(f.id)))
    data.revision++
    await Promise.all([
      tx.done,
      space.put(data, 'local'),
      ...removed.map((f) => files.delete(f.id)),
      ...uploads.filter((u) => ids.has(u.id)).map((u) => files.put(u.blob, u.id)),
    ])
  },
  async file(id) {
    const blob = await (await connection).get('files', id)
    if (!blob) throw new Error('找不到附件')
    return blob
  },
}
