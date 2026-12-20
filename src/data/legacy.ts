import { openDB, type DBSchema } from 'idb'
import type { Snapshot } from './types.ts'

interface Schema extends DBSchema {
  space: { key: string; value: Snapshot }
  files: { key: string; value: Blob }
}
// Do not create seeded data or change existing IndexedDB records during an upgrade.
async function readStore<K extends 'space' | 'files'>(store: K, key: string) {
  const db = await openDB<Schema>('shiguang-personal', 1, {
    upgrade(db) {
      db.createObjectStore('space')
      db.createObjectStore('files')
    },
  })
  try {
    return await db.get(store, key)
  } finally {
    db.close()
  }
}

export async function readLegacy() {
  if (typeof indexedDB === 'undefined') return undefined
  try {
    return await readStore('space', 'local')
  } catch {
    throw new Error('无法读取原浏览器数据。请允许本站使用浏览器存储后重试，原数据未被修改。')
  }
}
export async function legacyFile(id: string) {
  const file = await readStore('files', id)
  if (!file) throw new Error('原浏览器中的附件缺失，已暂停迁移，原数据未被修改。')
  return file
}
