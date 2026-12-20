import type { Entry, Category, ChartMetric, Flow } from './types.ts'
export const uid = () =>
  crypto.randomUUID?.() ??
  Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('')
const pad = (n: number) => String(n).padStart(2, '0')
export function stamp(d: Date) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
export function day(ago = 0, base = new Date()) {
  return stamp(new Date(base.getFullYear(), base.getMonth(), base.getDate() - ago))
}
export function clock(d = new Date()) {
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`
}
export function dateLabel(d: string) {
  if (d === day()) return '今天'
  if (d === day(1)) return '昨天'
  const [y, m, n] = d.split('-')
  return (day().startsWith(y) ? '' : y + '年') + +m + '月' + +n + '日'
}
export const sortEntries = (a: Entry, b: Entry) =>
  b.date.localeCompare(a.date) || b.time.localeCompare(a.time) || b.createdAt.localeCompare(a.createdAt)
export const themeColor = (c: Category) => ({ '--tone': `light-dark(${c.color},${c.dark})` })
export const money = (v: number) =>
  '¥' + v.toLocaleString('zh-CN', { maximumFractionDigits: 2, minimumFractionDigits: v % 1 ? 2 : 0 })
export const quantity = (metric: ChartMetric, v: number) =>
  metric === 'count' ? v + ' 条' : metric === 'km' ? v + ' 公里' : money(v)
export function sum(rows: Entry[], metric: ChartMetric) {
  return metric === 'count'
    ? rows.length
    : rows.reduce(
        (acc, r) =>
          acc +
          Math.round(
            (metric === 'net'
              ? r.booked === false
                ? 0
                : (r.flow ?? 'expense') === 'expense'
                  ? (r.cost ?? 0)
                  : r.flow === 'refund'
                    ? -(r.cost ?? 0)
                    : 0
              : metric === 'km'
                ? (r.km ?? 0)
                : r.booked !== false &&
                    (r.flow ?? 'expense') === (metric === 'cost' ? 'expense' : metric)
                  ? (r.cost ?? 0)
                  : 0) * 100
          ),
        0
      ) / 100
}
export function searchable(r: Entry, categories: Category[]) {
  return [
    r.title,
    r.text,
    r.date,
    categories.find((c) => c.id === r.categoryId)?.name,
    ...r.tags,
    r.cost,
    r.km,
    ...Object.entries(r.metadata).flat(),
    ...r.files.map((f) => f.name),
  ]
    .join(' ')
    .toLowerCase()
}
export const byteSize = (size: number) =>
  size > 1048575
    ? (size / 1048576).toFixed(1) + ' MB'
    : size > 1023
      ? (size / 1024).toFixed(1) + ' KB'
      : size + ' B'
export const tokens = (s: string) => [...new Set(s.split(/[\s，,、#]+/).filter(Boolean))]
export const fileType = (type: string) =>
  type.startsWith('image/')
    ? '图片'
    : type === 'application/pdf'
      ? 'PDF'
      : type.startsWith('text/')
        ? '文本'
        : '其他'

export const flowNames: Record<Flow, string> = {
  expense: '支出',
  income: '收入',
  refund: '退款',
  transfer: '转账',
  pending: '待确认',
}
export const bytes = (n: number) => (n >= 1024 ** 3 ? (n / 1024 ** 3).toFixed(2) + ' GB' : byteSize(n))
