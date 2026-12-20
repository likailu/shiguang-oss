export interface Category {
  id: string
  name: string
  color: string
  dark: string
  icon: string
  fields: string[]
}
export const scanNames = {
  idle: '待识别',
  queued: '排队中',
  running: '识别中',
  partial: '部分完成',
  failed: '识别失败',
  done: '已识别',
}
export interface Scan {
  localOnly: boolean
  status: keyof typeof scanNames
  done: number
  total: number
  page: number
  text: string
  engine: string
  warning: string
  note: string
  corrected: boolean
  token: string
  ignored: boolean
}
export interface Attachment {
  page?: number
  terms?: string[]
  status?: keyof typeof scanNames
  done?: number
  total?: number
  id: string
  name: string
  size: number
  type: string
}
export type Card = {
  id: string
  kind: '人物' | '物品' | '地点' | '项目' | '事件'
  name: string
  aliases: string[]
  date?: string
  count?: number
}
export type Fact = {
  card: string
  field: string
  value: string
  confirmed: boolean
  start?: string
  end?: string
  file?: string
  page?: number
}
export type SourceFact = Fact & { status: string; record: string; title: string; sourceDate: string }
export interface Entry {
  area?: 'work' | 'life'
  sensitive?: boolean
  context?: { cards: Card[]; facts: Fact[] }
  booked?: boolean
  later?: string
  organized?: boolean
  partOf?: string
  id: string
  title: string
  text: string
  categoryId: string
  date: string
  time: string
  createdAt: string
  updatedAt: string
  tags: string[]
  flow?: Flow
  deletedAt?: string
  cost: number | null
  km: number | null
  metadata: Record<string, string>
  files: Attachment[]
  favorite: boolean
  source: '示例' | '手动录入' | '快速记录' | '文件导入'
  icon?: string
}
export interface Conversation {
  id: string
  questions: { text: string; at: string }[]
  sample?: boolean
}
export interface RecordTemplate {
  id: string
  name: string
  title: string
  text: string
  categoryId: string
  tags: string[]
  fields: string[]
  flow: Flow
}
export interface SavedQuery {
  id: string
  name: string
  view: string
  params: string
  period: string
}
export interface Preferences {
  templates?: RecordTemplate[]
  queries?: SavedQuery[]
  name: string
  theme: 'light' | 'dark' | 'system'
  art: boolean
  compact: boolean
  suggestions: boolean
  confirmClassification: boolean
  model: string
  endpoint: string
}
export interface Snapshot {
  version: 1
  revision: number
  categories: Category[]
  entries: Entry[]
  tags: string[]
  chats: Conversation[]
  prefs: Preferences
}
export type Upload = Attachment & { blob: Blob }
export type Flow = 'expense' | 'income' | 'refund' | 'transfer' | 'pending'
export type ChartMetric = 'net' | 'cost' | 'km' | 'count' | Exclude<Flow, 'expense'>
export type Scope = 'all' | 'sample' | 'personal'
export type Counts = {
  total: number
  categories: Record<string, number>
  samples: number
  trash: number
  chats: number
}
export type Brief = Snapshot & {
  counts: Counts
  access: { area: 'life' | 'work' | 'all'; unlocked: boolean; limited: boolean; protected: boolean }
}
export interface StorageInfo extends Counts {
  database: string
  dbBytes: number
  folder: string
  attachments: number
  bytes: number
  trashBytes: number
  diskFree: number
  diskTotal: number
}
export interface ArchiveInfo {
  records: number
  trash: number
  files: number
  chats: number
  bytes: number
  verified: boolean
}
export type FilePage = {
  revision: number
  total: number
  bytes: number
  items: (Attachment & { title: string; category_id: string; record_id: string })[]
}
