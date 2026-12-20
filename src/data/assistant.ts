import { reportPeriod, bounds, specialPeriods } from './periods.ts'
import type { Category, Entry, Snapshot, Flow } from './types.ts'
import { clock, dateLabel, day, money, searchable, sortEntries, stamp, sum, uid } from './utils.ts'

export const examples = ['今天花了 32 元买咖啡', '昨天沿江跑了 5 公里', '备用画笔放在画室展架上']
export const prompts = [
  ['近 30 天花了多少？', 'wallet'],
  ['最近 7 天跑了多远？', 'run'],
  ['谁帮我修的空调？', 'home'],
  ['小禾推荐的民宿', 'pin'],
  ['打印机用什么墨盒？', 'folder'],
  ['为什么推迟导入？', 'work'],
  ['查找会员续费', 'wallet'],
  ['最近的读书笔记', 'book'],
  ['借书卡何时到期？', 'folder'],
]
const recordStart =
  /^(?:请)?(?:帮我|给我)?(?:记一下|记一笔|记一条|记下|记录一下|记录|存下|保存一下|记住)[，,：: ]*/
export function isNote(q: string) {
  return (
    !/[?？]|多少|几次|什么|哪[些里]|怎么|有没有/.test(q) &&
    (recordStart.test(q) ||
      /^(?:我)?(?:昨天|今天|前天).*(花了|跑了|买了|支付了|退款|退回|退了|报销|收入|转账|到账|收到)/.test(
        q
      ))
  )
}
export function detectFlow(text: string): Flow {
  const types: Flow[] = []
  if (/退款|退回|退还|退了|退货|返还|返现/.test(text)) types.push('refund')
  if (/转账|转入|转出|转给|提现|还款|转了/.test(text)) types.push('transfer')
  if (/工资|收入|奖金|薪水|收款|进账|赚了|利息|到账的报销|收到.{0,6}报销|报销.{0,6}到账/.test(text))
    types.push('income')
  if (/实付|实际付款|实际支付|消费|花费|花了|支付|支出|买了|购买|付了|缴费|结账|花\s*\d/.test(text))
    types.push('expense')
  if (
    types.length > 1 ||
    /支付失败|交易失败|已取消|预计|预算|拟定|打算|计划|待付|尚未|未付|未支付|申请报销/.test(text)
  )
    return 'pending'
  if (types.length) return types[0]
  if (/收到|到账/.test(text)) return 'income'
  return 'pending'
}
function parsedDay(text: string) {
  const date = text.match(/(?:(\d{4})年)?(\d{1,2})月(\d{1,2})[日号]?|(\d{4})[-/](\d{1,2})[-/](\d{1,2})/)
  if (date) {
    const d = new Date(
      Number(date[1] || date[4] || new Date().getFullYear()),
      Number(date[2] || date[5]) - 1,
      Number(date[3] || date[6])
    )
    if (d.getMonth() + 1 === Number(date[2] || date[5])) return stamp(d)
  }
  const week = text.match(/(上|这|本)(?:周|星期)([一二三四五六日天])/)
  if (week)
    return day(
      ((new Date().getDay() + 6) % 7) +
        (week[1] === '上' ? 7 : 0) -
        '一二三四五六日'.indexOf(week[2].replace('天', '日'))
    )
  return day(text.includes('前天') ? 2 : text.includes('昨天') ? 1 : 0)
}
export function draft(s: string, categories: Category[]): Entry {
  const text = s.replace(recordStart, '').trim() || s
  const currency = text.replace(/(\d)[,，](?=\d{3}(?:\D|$))/g, '$1')
  const amount =
    currency.match(
      /(?:实付|实际付(?:款)?|实际支付|支付成功|合计|总计|总共)\s*[:：]?\s*[-−+]?\s*[¥￥]?\s*[-−+]?\s*(\d+(?:\.\d+)?)/
    ) ||
    currency.match(
      /(?:支付|花了?|消费|付了|支出|买了)\s*[:：]?\s*[-−+]?\s*[¥￥]?\s*[-−+]?\s*(\d+(?:\.\d+)?)\s*(?:元|块)/
    ) ||
    currency.match(
      /(?:退款(?:金额|成功)?|退回|收入|工资|转账|报销|收款|到账)\s*[:：]?\s*[-−+]?\s*[¥￥]?\s*[-−+]?\s*(\d+(?:\.\d+)?)/
    ) ||
    currency.match(/(\d+(?:\.\d+)?)\s*(?:元|块)/) ||
    currency.match(/[¥￥]\s*(\d+(?:\.\d+)?)/)
  const distance = text.match(/(\d+(?:\.\d+)?)\s*(?:公里|千米|km)/i)
  const cost = amount ? Number(amount[1]) : null
  const km = distance && /跑|晨练/i.test(text) ? Number(distance[1]) : null
  const id =
    km !== null || /运动|健身|跑步|游泳|体重|锻炼/.test(text)
      ? 'run'
      : /维修|空调|钥匙|家里|家具/.test(text)
        ? 'home'
        : /会议|项目|工作|同事|客户/.test(text)
          ? 'work'
          : /护照|证件|合同|档案/.test(text)
            ? 'folder'
            : cost !== null || /购买|账单|发票/.test(text)
              ? 'wallet'
              : /读书|笔记|视频|文章|学习|https?:/.test(text)
                ? 'book'
                : /朋友|生日/.test(text)
                  ? 'people'
                  : /旅行|旅游|日记/.test(text)
                    ? 'pin'
                    : 'home'
  const categoryId = (
    categories.find((c) => text.includes(c.name)) ??
    categories.find((c) => c.id === id) ??
    categories[0]
  ).id
  const short = text.replace(/^(今天|昨天|前天)/, '').split(/[，,。！!？?\n]/)[0] || text
  const date = parsedDay(text)
  const metadata: Record<string, string> = {}
  const minutes = text.match(/(\d+)\s*分钟/)
  if (km !== null) metadata['运动类型'] = '跑步'
  if (minutes && categoryId === 'run') metadata['用时（分钟）'] = minutes[1]
  return {
    id: uid(),
    title: short.slice(0, 32),
    text,
    categoryId,
    cost,
    flow: cost == null ? 'expense' : detectFlow(text),
    km,
    date,
    time: clock(),
    favorite: false,
    metadata,
    tags: [...new Set(text.match(/咖啡|跑步|空调|维修|会议|旅行|读书|购物|订阅|项目/g) || [])],
    createdAt: '',
    updatedAt: '',
    files: [],
    source: s ? '快速记录' : '手动录入',
  }
}
export interface Reply {
  answer: string
  records: Entry[]
  next: string[]
  metric?: 'cost' | 'km'
}
export function respond(q: string, data: Snapshot, previous?: Reply, now = new Date()): Reply {
  const reply = (
    answer: string,
    records: Entry[] = [],
    next: string[] = [],
    metric?: Reply['metric']
  ) => ({ answer, records, next, metric })
  const personal = data.entries.some((row) => row.source !== '示例')
  const visible = (row: Entry) => !personal || row.source !== '示例'
  const ref = previous?.records.filter(visible) ?? []
  const follow =
    ref.length > 0 &&
    /^(那|这些|其中|这一|总共|合计|多少|具体|电话|他|哪笔|有保修|还有保修|查看来源|只看|最长|哪次)/.test(
      q
    )
  const { start, end, when } = periodOf(q, now)
  let list =
    follow && !start
      ? ref.slice()
      : data.entries
          .filter((r) => visible(r) && (!start || (r.date >= start && r.date <= end)))
          .sort(sortEntries)
  const none = () =>
    reply(
      when + '没有找到足够的相关记录。试试其他关键词，或先记下一条信息。',
      [],
      ['近 30 天花了多少？', '最近 7 天跑了多远？']
    )
  const has = (k: string) => (r: Entry) => searchable(r, data.categories).includes(k.toLowerCase())
  const topic = [
    '空调',
    '云师傅',
    '小禾',
    '民宿',
    '打印机',
    '墨盒',
    '咖啡',
    '订阅',
    '会员',
    '护照',
    '借书卡',
    '跑鞋',
    '钥匙',
    '通勤',
    '读书',
    '笔记',
    'MacBook',
    '阿栗',
    '云湾',
    '大理',
    '纳瓦尔',
    '项目',
    '搜索',
    '发票',
    '湖边',
    '体重',
    ...data.tags.filter((t) => t !== '跑步' && t.length >= 2),
  ].find((k) => q.toLowerCase().includes(k.toLowerCase()))
  const category = data.categories.find((c) => q.includes(c.name))
  if (category) list = list.filter((r) => r.categoryId === category.id)
  if (topic) list = list.filter(has(topic))
  if (!list.length) return none()
  if (/哪笔|最贵|最大一笔/.test(q)) {
    const big = list
      .filter((r) => r.cost != null && (r.flow ?? 'expense') === 'expense')
      .sort((a, b) => b.cost! - a.cost!)[0]
    return big
      ? reply(
          '金额最高的一笔是「' + big.title + '」，共 ' + money(big.cost!) + '。',
          [big],
          ['近 30 天花了多少？']
        )
      : none()
  }
  if (/电话|联系方式/.test(q)) {
    const contact = list.find((r) => r.text.match(/1\d{2}[\d *-]{8,}/) || r.metadata['联系方式'])
    return contact
      ? reply(contact.metadata['联系方式'] || contact.text, [contact], ['有保修吗？'])
      : none()
  }
  if (/保修|质保/.test(q)) {
    const match = list.find((r) => /保修|质保/.test(r.text))
    return match
      ? reply(match.text, [match])
      : reply(
          '现有记录里没有写明保修期限，无法判断是否还在保修期内。',
          list.filter(has('空调')).slice(0, 2),
          ['谁帮我修的空调？']
        )
  }
  if (/修.*空调|空调.*修|谁帮我修|维修师傅/.test(q) && !/全部|历史|总共/.test(q)) {
    const r = list.find(
      (x) => has('空调')(x) && /维修|修理|修了|修好|更换|修空调/.test(x.title + x.text)
    )
    return r
      ? reply(
          dateLabel(r.date) + '的记录里写着，' + r.text,
          [r],
          ['他的电话是多少？', '有保修吗？', '空调历史记录']
        )
      : none()
  }
  const flow = /退款|退回/.test(q)
    ? 'refund'
    : /转账/.test(q)
      ? 'transfer'
      : /收入|工资|报销|进账/.test(q)
        ? 'income'
        : undefined
  if (flow) {
    const rows = list.filter((r) => r.flow === flow && r.cost != null)
    return rows.length
      ? reply(
          (when || '匹配的记录中') +
            '有 ' +
            rows.length +
            ' 笔' +
            { income: '收入', refund: '退款', transfer: '转账' }[flow] +
            '，共 ' +
            money(sum(rows, flow)) +
            '。',
          rows
        )
      : none()
  }
  const spending = /花[了费]|支出|多少钱|多少元|消费|开销|账单|开支/.test(q)
  // Respect an explicit item name even when it isn't one of the suggested topics.
  if (spending && !topic && !category && !follow) {
    const item = q
      .replace(
        /(?:最近|过去|近)?\s*(?:30|7|七)\s*天|近一个月|最近一周|今天|昨天|本月|本周|这周|这个月|上个月|上月|上周|上星期|今年/g,
        ''
      )
      .replace(
        /花了?|花费|支出|开销|开支|账单|消费|合计|一共|总共|总计|多少|金额|支出|费用|统计|查询|汇总|全部|所有|帮我|请问|看看|这段时间|最近|记录|[的我共买了在用钱元呢吗啊有？?，,。\s]/g,
        ''
      )
    if (item.length >= 2) list = list.filter(has(item))
  }
  if (!spending && (/跑(?!鞋)|公里|里程/.test(q) || (follow && previous?.metric === 'km'))) {
    let runs = list.filter((r) => r.km != null)
    if (/最长|最远/.test(q)) runs = runs.sort((a, b) => b.km! - a.km!).slice(0, 1)
    if (!runs.length) return none()
    return reply(
      (when || '匹配的记录中') +
        '有 ' +
        runs.length +
        ' 次跑步，平均每次 ' +
        (sum(runs, 'km') / runs.length).toFixed(1) +
        ' 公里。',
      runs,
      ['哪次跑得最远？', '近 30 天跑了多少公里？'],
      'km'
    )
  }
  if (spending || /合计|总共/.test(q) || (follow && previous?.metric === 'cost')) {
    const costs = list.filter((r) => r.cost != null && (r.flow ?? 'expense') === 'expense')
    return costs.length
      ? reply(
          (when || '匹配的记录中') + '有 ' + costs.length + ' 笔支出，按已确认的金额汇总。',
          costs,
          ['哪笔最贵？', '本月花了多少？', '会员一共花了多少？'],
          'cost'
        )
      : none()
  }
  const key = /推迟|延期|延后|批量导入/.test(q) ? '批量导入' : /读了什么/.test(q) ? '读书' : topic
  if (key && !topic) list = list.filter(has(key))
  if (!key && !follow && !category) {
    const term = q
      .replace(
        /查找|查一下|帮我|我想|搜索|查询|有哪些|什么|资料|记录|看看|最近|今天|昨天|本月|这个月|这周|全部|所有|的|[?？。 ]|近\d+天/g,
        ''
      )
      .toLowerCase()
    if (term) {
      const pairs = Array.from({ length: Math.max(1, term.length - 1) }, (_, i) => term.slice(i, i + 2))
      list = list
        .map((r) => {
          const t = searchable(r, data.categories)
          return { r, score: t.includes(term) ? 500 : pairs.filter((p) => t.includes(p)).length }
        })
        .filter(({ score }) => score >= Math.max(1, pairs.length * 0.28))
        .sort((a, b) => b.score - a.score)
        .map((a) => a.r)
    } else if (!when && !/记录|全部/.test(q)) return none()
  }
  if (!list.length) return none()
  if (
    /何时|什么|哪里|为什么|哪款|是谁|哪家|到期|多少号|推荐|推迟|上次|最近一次/.test(q) ||
    list.length === 1
  )
    return reply(list[0].text || list[0].title, [list[0]], ['最近的读书笔记', '近 30 天花了多少？'])
  return reply('找到 ' + list.length + ' 条相关记录。', list, [])
}

export function periodOf(q: string, now: Date) {
  const future = q.match(/(?:未来|接下来|今后)\s*(30|7|七)\s*天/)
  if (future) {
    const days = future[1] === '30' ? 30 : 7
    return { start: stamp(now), end: day(1 - days, now), when: '未来 ' + days + ' 天' }
  }
  const code = reportPeriod(q)
  if (code) return { ...bounds(code, now), when: specialPeriods[code] }
  let start = '',
    end = stamp(now),
    when = ''
  if (q.includes('去年')) {
    const year = now.getFullYear() - 1
    start = year + '-01-01'
    end = year + '-12-31'
    when = '去年'
  } else if (/上个?月/.test(q)) {
    start = stamp(new Date(now.getFullYear(), now.getMonth() - 1, 1))
    end = day(now.getDate(), now)
    when = '上个月'
  } else if (/本月|这个月/.test(q)) {
    start = end.slice(0, 8) + '01'
    when = '本月'
  } else if (/本周|这周/.test(q)) {
    start = day((now.getDay() + 6) % 7, now)
    when = '本周'
  } else if (/上周|上星期/.test(q)) {
    const offset = (now.getDay() + 6) % 7
    start = day(offset + 7, now)
    end = day(offset + 1, now)
    when = '上周'
  } else if (/今年/.test(q)) {
    start = end.slice(0, 4) + '-01-01'
    when = '今年'
  } else if (q.includes('昨天')) {
    start = end = day(1, now)
    when = '昨天'
  } else if (q.includes('今天')) {
    start = end
    when = '今天'
  } else if (/30\s*天|近一个月/.test(q)) {
    start = day(29, now)
    when = '近 30 天'
  } else if (/7\s*天|一周|七天/.test(q)) {
    start = day(6, now)
    when = '最近 7 天'
  }
  return { start, end, when }
}
