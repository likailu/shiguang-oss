export type CopyField = { label: string; text: string }
export function copyFields(text: string, fields: Record<string, string> = {}): CopyField[] {
  const found: CopyField[] = []
  const seen = new Set<string>()
  const add = (label: string, value: string) => {
    const text = value.trim()
    if (text && !seen.has(text)) {
      seen.add(text)
      found.push({ label, text })
    }
  }
  for (const [name, value] of Object.entries(fields)) {
    if (/订单|单号|编号|流水|电话|手机|邮箱|地址|账号|卡号/.test(name)) add(name, value)
  }
  for (const m of text.matchAll(
    /(?:商户订单号|订单(?:编号|号码|号)?|交易(?:流水号|编号|单号|号)|流水号|单号|order(?:\s*id)?)\s*[：:#]?\s*([a-z0-9][a-z0-9_-]{3,79})/gi
  ))
    add('单号', m[1])
  for (const m of text.matchAll(
    /(?<![A-Za-z0-9])(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?![A-Za-z0-9])/g
  ))
    add('电话', m[0].replace(/[ -]/g, ''))
  return found
}
