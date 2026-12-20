import { repository } from './repository.ts'
import { download } from './files.ts'
import { day } from './utils.ts'
import type { Snapshot, Upload } from './types.ts'

async function encoded(blob: Blob) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1])
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(blob)
  })
}
export async function backup(data: Snapshot, read: (id: string) => Promise<Blob> = repository.file) {
  const blobs: Record<string, string> = {}
  for (const f of data.entries.flatMap((e) => e.files)) blobs[f.id] = await encoded(await read(f.id))
  if (read === repository.file && (await repository.revision()).revision !== data.revision)
    throw new Error('备份期间数据已变化，请刷新后重新导出')
  download(
    new Blob([JSON.stringify({ data, blobs })], { type: 'application/json' }),
    '拾光备份-' + day() + '.json'
  )
}
export function unpack(raw: string) {
  const { data, blobs } = JSON.parse(raw) as { data: Snapshot; blobs: Record<string, string> }
  function check(ok: unknown) {
    if (!ok) throw new Error('备份格式不正确')
  }
  const strings = (a: unknown) => Array.isArray(a) && a.every((v) => typeof v === 'string')
  const ids = new Set<string>()
  const id = (k: string) => {
    check(typeof k === 'string' && /^[a-zA-Z0-9-]+$/.test(k) && !ids.has(k))
    ids.add(k)
  }
  check(
    data.version === 1 &&
      strings(data.tags) &&
      data.categories.length &&
      typeof data.prefs.name === 'string'
  )
  check(['light', 'dark', 'system'].includes(data.prefs.theme))
  check(typeof data.prefs.model === 'string' && typeof data.prefs.endpoint === 'string')
  for (const c of data.categories) {
    id(c.id)
    check(
      strings([c.name, c.icon, c.color, c.dark]) &&
        strings(c.fields) &&
        [c.color, c.dark].every((s) => /^#[\da-f]{6}$/i.test(s))
    )
  }
  const uploads: Upload[] = []
  for (const r of data.entries) {
    id(r.id)
    check(
      data.categories.some((c) => c.id === r.categoryId) &&
        strings(r.tags) &&
        strings([r.title, r.text, r.date, r.time, r.createdAt, r.updatedAt, r.source])
    )
    check(
      [r.km, r.cost].every((v) => v === null || (Number.isFinite(v) && v >= 0)) &&
        strings(Object.values(r.metadata))
    )
    for (const f of r.files) {
      id(f.id)
      check(strings([f.name, f.type, blobs[f.id]]) && f.size <= 25 * 1024 * 1024)
      const bytes = Uint8Array.from(atob(blobs[f.id]), (c) => c.charCodeAt(0))
      check(bytes.length === f.size)
      uploads.push({ ...f, blob: new Blob([bytes], { type: f.type }) })
    }
  }
  for (const c of data.chats) {
    id(c.id)
    check(
      c.questions.length && c.questions.every((q) => strings([q.text, q.at]) && !isNaN(Date.parse(q.at)))
    )
  }
  return { data, uploads }
}
