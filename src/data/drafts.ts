import { openDB, type DBSchema } from 'idb'
import type { Entry, Upload } from './types'
export interface Draft {
  entry: Entry
  files: Upload[]
  at: number
}
interface DraftDB extends DBSchema {
  edits: { key: string; value: Draft }
}
let connection: ReturnType<typeof openDB<DraftDB>> | undefined
const db = () =>
  (connection ??= openDB<DraftDB>('shiguang-editor', 1, {
    upgrade(database) {
      database.createObjectStore('edits')
    },
  }))
export const drafts = {
  async list() {
    return (await (await db()).getAll('edits')).sort((a, b) => b.at - a.at)
  },
  async put(entry: Entry, files: Upload[]) {
    const row = JSON.parse(JSON.stringify(entry)) as Entry
    const ids = new Set(row.files.map((f) => f.id))
    await (
      await db()
    ).put('edits', { entry: row, files: files.filter((f) => ids.has(f.id)), at: Date.now() }, row.id)
  },
  async remove(id: string) {
    await (await db()).delete('edits', id)
  },
  async count() {
    return (await db()).count('edits')
  },
  async clear() {
    await (await db()).clear('edits')
  },
}
