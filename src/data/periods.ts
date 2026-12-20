import { day, stamp } from './utils.ts'
export const specialPeriods = {
  weeks: '最近四周（含本周）',
  quarter: '上季度',
  year: '今年',
  lastYear: '去年同期',
} as const
export function bounds(code: string, now = new Date()) {
  const year = now.getFullYear(),
    month = now.getMonth()
  let start = '',
    end = day(0, now)
  if (code === 'weeks') start = day(21 + ((now.getDay() + 6) % 7), now)
  else if (code === 'quarter') {
    const m = month - (month % 3)
    start = stamp(new Date(year, m - 3, 1))
    end = stamp(new Date(year, m, 0))
  } else if (code === 'year') start = year + '-01-01'
  else if (code === 'lastYear') {
    start = year - 1 + '-01-01'
    end = previousYear(end)
  } else if (/^\d+$/.test(code)) start = day(Number(code) - 1, now)
  return { start, end: start ? end : '' }
}
export function previousYear(value: string) {
  const date = new Date(value + 'T12:00'),
    m = date.getMonth()
  date.setFullYear(date.getFullYear() - 1)
  if (date.getMonth() !== m) date.setDate(0)
  return stamp(date)
}
export function comparePeriod(start: string, end: string, year: boolean) {
  if (year) return { start: previousYear(start), end: previousYear(end) }
  const a = new Date(start + 'T12:00'),
    b = new Date(end + 'T12:00')
  if (a.getDate() === 1 && b.getDate() === new Date(b.getFullYear(), b.getMonth() + 1, 0).getDate()) {
    const months = (b.getFullYear() - a.getFullYear()) * 12 + b.getMonth() - a.getMonth() + 1
    return { start: stamp(new Date(a.getFullYear(), a.getMonth() - months, 1)), end: day(1, a) }
  }
  return { start: day(1 + Math.round((+b - +a) / 86400000), a), end: day(1, a) }
}
export function calendar(start: string, end: string) {
  const dates: string[] = []
  for (
    let d = new Date(start + 'T12:00');
    stamp(d) <= end && dates.length < 370;
    d.setDate(d.getDate() + 1)
  )
    dates.push(stamp(d))
  return dates
}
export function groupDays(dates: string[], input: Record<string, number>, mode: string) {
  const groups: { start: string; end: string; value: number | null }[] = []
  for (const d of dates) {
    if (
      !groups.length ||
      mode === 'day' ||
      (mode === 'week' && new Date(d + 'T12:00').getDay() === 1) ||
      (mode === 'month' && d.endsWith('-01'))
    )
      groups.push({ start: d, end: d, value: null })
    const item = groups[groups.length - 1]
    item.end = d
    if (Object.hasOwn(input, d)) item.value = Math.round(((item.value ?? 0) + input[d]) * 100) / 100
  }
  return groups
}
export function reportPeriod(text: string) {
  if (/(?:最近|过去|近)?\s*(?:四|4)\s*周/.test(text)) return 'weeks'
  if (/上(?:个)?季度/.test(text)) return 'quarter'
  if (/去年同期/.test(text) && !text.includes('今年')) return 'lastYear'
  if (/今年/.test(text)) return 'year'
  return ''
}
