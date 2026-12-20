import type {
  Snapshot,
  Upload,
  Entry,
  ChartMetric,
  Brief,
  Scope,
  FilePage,
  Conversation,
  StorageInfo,
  ArchiveInfo,
} from './types.ts'
import { demo } from './seed.ts'

export type SourceRef = { label: string; record: string; file?: string; page: number }
export interface Status {
  initialized: boolean
  authenticated: boolean
  tokenRequired: boolean
}
export interface Match {
  field: string
  file?: string
  page?: number
}
export interface Page {
  days?: Record<string, number>
  hits?: Record<string, Match>
  incomplete?: number
  running?: number
  sums?: Record<string, number>
  revision: number
  total: number
  entries: Entry[]
  terms: string[]
  fuzzy: boolean
  snippets?: Record<string, string>
}
export interface Statistics {
  count: number
  revision: number
  total: number
  days: Record<string, number>
  categories: Record<string, number>
}
export class Conflict extends Error {}
export class Unauthorized extends Error {}

let privateKey = ''
export function setPrivate(value: string) {
  privateKey = value
}
export function setArea(value: string) {
  sessionStorage.setItem('sg-area', value)
}
export async function request(path: string, options: RequestInit = {}) {
  let result: Response
  try {
    result = await fetch('/api/' + path, {
      ...options,
      credentials: 'same-origin',
      cache: 'no-store',
      headers: {
        'X-Shiguang': '1',
        'X-Shiguang-Private': privateKey,
        'X-Shiguang-Area':
          (typeof sessionStorage !== 'undefined' && sessionStorage.getItem('sg-area')) || 'all',
        ...options.headers,
      },
    })
  } catch (err) {
    if (options.signal?.aborted) throw err
    throw new Error('无法连接拾光服务，请检查网络后重试')
  }
  if (!result.ok) {
    const error = await result.json().catch(() => null)
    const msg = error?.detail || '请求失败，请稍后重试'
    if (result.status === 409) throw new Conflict(msg)
    if (result.status === 401 && path !== 'auth/login') {
      if (typeof window !== 'undefined') window.dispatchEvent(new Event('sg-expired'))
      throw new Unauthorized(msg)
    }
    throw new Error(msg)
  }
  return result
}
export async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  return (await request(path, { signal })).json()
}
export async function send(path: string, method: string, value: unknown, uploads: Upload[] = []) {
  const payload = JSON.stringify(value)
  if (!uploads.length) {
    return (
      await request(path, { method, body: payload, headers: { 'Content-Type': 'application/json' } })
    ).json()
  }
  const body = new FormData()
  body.set('payload', payload)
  for (const f of uploads) body.append('files', f.blob, f.id)
  return (await request(path, { method, body })).json()
}

export function changes(previous: Snapshot, next: Snapshot) {
  const prior = new Map(previous.entries.map((r) => [r.id, r]))
  const entries = next.entries.filter((r) => {
    const changed = JSON.stringify(prior.get(r.id)) !== JSON.stringify(r)
    prior.delete(r.id)
    return changed
  })
  const lists = Object.fromEntries(
    (['categories', 'tags', 'chats', 'prefs'] as const)
      .filter((k) => JSON.stringify(previous[k]) !== JSON.stringify(next[k]))
      .map((k) => [k, next[k]])
  )
  return { revision: previous.revision, entries, delete: [...prior.keys()], ...lists }
}

async function save(next: Snapshot, uploads: Upload[] = [], previous?: Snapshot) {
  const body = previous ? changes(previous, next) : next
  const ids = new Set(body.entries.flatMap((e) => e.files.map((f) => f.id)))
  const result = await send(
    'workspace',
    previous ? 'PATCH' : 'PUT',
    body,
    uploads.filter((u) => ids.has(u.id))
  )
  next.revision = result.revision
}

async function load(brief = false): Promise<Snapshot> {
  const existing = await get<Snapshot | null>(brief ? 'workspace?brief=true' : 'workspace')
  if (existing) return existing
  // Only a revision-zero server can accept the initial import. Never erase the original browser data.
  const { readLegacy, legacyFile } = await import('./legacy.ts')
  const local = await readLegacy()
  const next = local ?? demo()
  next.revision = 0
  const uploads: Upload[] = []
  for (const f of next.entries.flatMap((e) => e.files)) {
    uploads.push({ ...f, blob: await legacyFile(f.id) })
  }
  try {
    await save(next, uploads)
  } catch (err) {
    if (!(err instanceof Conflict)) throw err
    const winner = await get<Snapshot | null>(brief ? 'workspace?brief=true' : 'workspace')
    if (winner) return winner
    throw err
  }
  return brief ? get<Brief>('workspace?brief=true') : next
}

export const repository = {
  async recall(
    input: object,
    signal: AbortSignal
  ): Promise<
    | (Page & { answer: string; refs: SourceRef[]; card?: string; choices?: import('./types').Card[] })
    | null
  > {
    return (
      await request('recall', {
        method: 'POST',
        signal,
        body: JSON.stringify(input),
        headers: { 'Content-Type': 'application/json' },
      })
    ).json()
  },
  review: (key: string) => get<import('./review').Review>('review/' + key),
  duplicates: (body: object) => send('duplicates', 'POST', body),
  rebuild: () => send('rebuild', 'POST', {}),
  vision: () => get<{ configured: boolean; enabled: boolean }>('vision'),
  configure: (options: object) => send('vision', 'PUT', options),
  scan: (key: string, page = 1) => get<import('./types').Scan>('scans/' + key + '?page=' + page),
  retry: (key: string) => send('scans/' + key, 'POST', {}),
  correct: (key: string, value: object) => send('scans/' + key, 'PUT', value),
  status: () => get<Status>('auth/status'),
  login: (setup: boolean, password: string, token = '') =>
    send('auth/' + (setup ? 'setup' : 'login'), 'POST', { password, token }),
  logout: () => send('auth/logout', 'POST', {}),
  password: (current: string, password: string) => send('auth/password', 'POST', { current, password }),
  revision: () => get<{ revision: number }>('revision'),
  load,
  brief: () => load(true) as Promise<Brief>,
  full: (trash = false, signal?: AbortSignal) =>
    get<Snapshot>('workspace?include_trash=' + trash, signal),
  detail: (id: string, signal?: AbortSignal) =>
    get<{ entry: Entry; related: Entry[]; revision: number }>(
      'records/' + encodeURIComponent(id),
      signal
    ),
  patch: (revision: number, value: object, uploads: Upload[] = []) =>
    send('workspace', 'PATCH', { ...value, revision }, uploads),
  thread: (key: string, signal: AbortSignal) =>
    get<Conversation>('history/' + encodeURIComponent(key), signal),
  history: (page: number, signal: AbortSignal) =>
    get<{ revision: number; chats: Conversation[] }>('history?page=' + page, signal),
  storage: () => get<StorageInfo>('storage'),
  files: (params: URLSearchParams, signal: AbortSignal) => get<FilePage>('files?' + params, signal),
  async archive(file: File, revision: number, apply = false): Promise<ArchiveInfo> {
    const body = new FormData()
    body.set('archive', file)
    return (
      await request('backup?revision=' + revision, {
        method: apply ? 'PUT' : 'POST',
        headers: { 'X-Shiguang-Full': '1' },
        body,
      })
    ).json()
  },
  async exportZip() {
    const result = await request('backup', { headers: { 'X-Shiguang-Full': '1' } })
    return result.blob()
  },
  save,
  search: (params: URLSearchParams, signal: AbortSignal) => get<Page>('records?' + params, signal),
  statistics: (
    metric: ChartMetric,
    start: string,
    end: string,
    signal: AbortSignal,
    scope: Scope = 'personal'
  ) =>
    get<Statistics>(
      'statistics?' + new URLSearchParams({ metric, start, end, scope, withCount: 'true' }),
      signal
    ),
  async file(id: string, type = 'application/octet-stream') {
    const content = await (await request('files/' + encodeURIComponent(id))).blob()
    return content.slice(0, content.size, type)
  },
}
