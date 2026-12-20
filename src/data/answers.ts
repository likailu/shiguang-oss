import { periodOf, respond, type Reply } from './assistant.ts'
import { calendar, groupDays, comparePeriod } from './periods.ts'
import { money, quantity, stamp } from './utils.ts'
import { repository, type SourceRef, type Page } from './repository.ts'
import type { Snapshot, Conversation, ChartMetric } from './types.ts'

type Question = Conversation['questions'][number]
export type Round = Reply & {
  refs?: SourceRef[]
  card?: string
  choices?: import('./types').Card[]
  groups?: { start: string; end: string; label: string }[]
  params?: URLSearchParams
  question: Question
  result: Page
  amount?: number
}
export function questionParams(
  question: Question,
  data: Snapshot,
  scope: string,
  previous?: URLSearchParams
) {
  const q = question.text.trim()
  const { start, end } = periodOf(q, new Date(question.at))
  const follow =
    !!previous &&
    /^(那|这些|上个?月呢|上周呢|本月呢|收入呢|退款呢|其中|这一|总共|合计|多少|具体|电话|他|哪笔|有保修|还有保修|查看来源|只看|最长|哪次)/.test(
      q
    )
  const params = follow ? new URLSearchParams(previous) : new URLSearchParams({ scope, size: '12' })
  params.delete('largest')
  params.delete('series')
  if (/每周|按周|每月|按月|四周|4周|同比|环比|和去年同期|今年.*去年同期/.test(q))
    params.set('series', 'true')
  if (!start && params.has('series') && !params.has('start')) {
    const d = new Date(question.at)
    params.set('start', d.getFullYear() + '-01-01')
    params.set('end', stamp(d))
  }
  if (start) {
    params.set('start', start)
    params.set('end', end)
  }
  let metric: ChartMetric = /净支出/.test(q)
    ? 'net'
    : /退款|退回/.test(q)
      ? 'refund'
      : /转账/.test(q)
        ? 'transfer'
        : /收入|报销|进账/.test(q)
          ? 'income'
          : /花[了费]|支出|多少钱|多少元|消费|开销|账单|开支|哪笔|最贵/.test(q)
            ? 'cost'
            : /跑(?!鞋)|公里|里程/.test(q)
              ? 'km'
              : 'count'
  if (/^(查找|搜索|查一下)/.test(q) && !/多少|合计|净支出/.test(q)) metric = 'count'
  if (follow && metric === 'count' && !/保修|质保|电话|联系方式/.test(q))
    metric = (params.get('metric') as ChartMetric) || 'count'
  if (metric === 'count') {
    params.delete('metric')
    params.delete('summary')
  }
  if (metric !== 'count') {
    params.set('metric', metric)
    params.set('summary', 'true')
  }
  if (/最远|最长|最贵|最大一笔|哪笔|哪次/.test(q)) params.set('largest', 'true')
  const category = data.categories.find((c) => q.includes(c.name))
  if (category) params.set('category', category.id)
  let term = q
    .replace(
      /(?:最近|过去|近)?\s*(?:四|4)\s*周|上个?季度|每周|按周|每月|按月|[和与比]?去年同期|同比|环比|分别|对比|相比|比较|变化|增长|下降|情况|跑量|跑距|每个?月/g,
      ''
    )
    .replace(
      /(?:未来|接下来|今后|最近|过去|近)?\s*(?:30|7|七)\s*天|近一个月|最近一周|今天|昨天|本月|本周|这周|这个月|上个月|上月|上周|上星期|今年|去年/g,
      ''
    )
    .replace(/查找|查一下|帮我|我想|搜索|查询|有哪些|什么|资料|记录|看看|最近|全部|所有|的|[?？。]/g, '')
    .trim()
  if (follow) {
    if (/电话|联系方式|有保修|还有保修|查看来源/.test(q)) return params
    term = term.replace(/^(那|这些|其中|这一|具体|只看|还有)/, '').replace(/[呢呀吗]$/, '')
  }
  if (category) term = term.replace(category.name, '')
  if (metric !== 'count') {
    term = term
      .replace(/打车费/g, '打车')
      .replace(
        /哪次|哪笔|最贵|最大一笔|跑步|跑了?|多远|最远|里程|公里|花了?|花费|支出|开销|开支|账单|消费|合计|净|一共|总共|总计|多少|金额|费用|统计|汇总|收入|报销|退款|退回|转账|进账|[我共买了在用钱元呢吗啊有？?，,。\s]/g,
        ''
      )
  } else if (/推迟|延期|延后/.test(q) && q.includes('导入')) term = '批量导入'
  else if (/修.*空调|空调.*修/.test(q) && /谁|哪|上次/.test(q)) term = '修空调'
  else
    term = term
      .replace(/推荐|使用|哪款|何时|为什么|哪里|上次|哪个|是谁|用的?|叫什么|在哪|到期日|历史|一下/g, ' ')
      .trim()
  if (follow && category) params.delete('q')
  const order = q.match(
    /(?:订单(?:编号|号码|号)?|交易(?:流水号|编号|单号|号)|流水号|单号)\s*[：:#]?\s*([a-zA-Z0-9][a-zA-Z0-9_-]{3,79})/
  )
  if (order) term = '订单号 ' + order[1]
  if (term) params.set('q', term.slice(0, 500))
  return params
}

export async function answerThread(
  chat: Conversation,
  data: Snapshot,
  scope: string,
  expanded: boolean,
  signal: AbortSignal
) {
  let last: URLSearchParams | undefined
  const plans = chat.questions.map((question) => {
    last = questionParams(question, data, scope, last)
    return { question, params: last }
  })
  const recent = expanded
    ? plans
    : plans.slice(
        -(/^(他|这些|还有|有保修|那|哪次|哪笔|其中|查看来源)/.test(plans.at(-1)?.question.text || '')
          ? 2
          : 1)
      )
  let previous: Reply | undefined
  const rounds: Round[] = []
  const cache = new Map<string, Page>()
  for (const { question, params } of recent) {
    if (/(未来|接下来|今后)\s*(30|7|七)\s*天/.test(question.text) && /到期|过期/.test(question.text)) {
      rounds.push({
        question,
        answer: '当前只能按记录日期筛选，无法据此判断哪些项目会到期。请核对原件上的到期日。',
        records: [],
        next: [],
        result: { revision: data.revision, total: 0, entries: [], terms: [], fuzzy: false },
      })
      previous = undefined
      continue
    }
    if (scope === 'personal' && !params.has('series')) {
      const context = await repository.recall(
        {
          text: question.text,
          at: stamp(new Date(question.at)),
          start: params.get('start') || undefined,
          end: params.get('end') || undefined,
          history: chat.questions
            .slice(0, chat.questions.indexOf(question))
            .slice(-12)
            .map((x) => x.text),
        },
        signal
      )
      if (context) {
        const round: Round = {
          question,
          answer: context.answer,
          result: context,
          records: context.entries,
          refs: context.refs,
          choices: context.choices,
          card: context.card,
          next: context.card ? ['他的电话呢？', '还有保修吗？'] : [],
        }
        rounds.push(round)
        previous = round
        continue
      }
    }
    const query = params.toString()
    const result = cache.get(query) ?? (await repository.search(params, signal))
    cache.set(query, result)
    const metric = params.get('metric')
    const rows = result.entries
    const contextual = rows.map((row) =>
      result.hits?.[row.id]?.file ? { ...row, text: result.snippets?.[row.id] || row.text } : row
    )
    const reply = respond(
      question.text,
      { ...data, entries: contextual },
      previous,
      new Date(question.at)
    )
    const round: Round = { ...reply, question, result }
    if (metric && rows.length) {
      const max = params.has('largest')
      const value = max
        ? ((metric === 'km' ? rows[0].km : rows[0].cost) ?? 0)
        : Math.round(Object.values(result.sums ?? {}).reduce((a, b) => a + b, 0) * 100) / 100
      const label = (
        {
          net: '净支出',
          cost: '支出',
          income: '收入',
          refund: '退款',
          transfer: '转账',
          km: '跑步',
        } as Record<string, string>
      )[metric]
      round.records = max ? rows.slice(0, 1) : rows
      round.answer = max
        ? '最高的一笔是「' +
          rows[0].title +
          '」，' +
          (metric === 'km' ? value + ' 公里' : money(value)) +
          '。'
        : (periodOf(question.text, new Date(question.at)).when || '匹配的记录中') +
          '有 ' +
          result.total +
          (metric === 'km' ? ' 次' : ' 笔') +
          label +
          '，' +
          (metric === 'km'
            ? '平均每次 ' + (value / result.total).toFixed(1) + ' 公里。'
            : '共 ' + money(value) + '。')
      round.metric = !max && (metric === 'cost' || metric === 'km') ? metric : undefined
      round.amount = value
    } else if (rows.length && !reply.records.length && !/保修|质保|电话|联系方式/.test(question.text)) {
      round.answer =
        result.total === 1
          ? contextual[0].text || rows[0].title
          : '找到 ' + result.total + ' 条' + (result.fuzzy ? '相近' : '相关') + '记录。'
      round.records = rows
    }
    if (!rows.length) {
      round.metric = undefined
      round.records = []
      round.answer =
        '未找到符合条件的记录。' +
        (result.incomplete
          ? '当前范围还有 ' + result.incomplete + ' 个附件未完整识别。'
          : '试试其他关键词。')
    }
    if (params.has('series') && params.get('start') && params.get('end')) {
      const start = params.get('start')!,
        end = params.get('end')!,
        metric = (params.get('metric') || 'count') as ChartMetric
      const mode = /每周|按周|四周|4周/.test(question.text) ? 'week' : 'month'
      const values = groupDays(calendar(start, end), result.days ?? {}, mode)
      round.params = params
      round.groups = values.map((x) => ({
        ...x,
        label: x.value === null ? '无记录' : quantity(metric, x.value),
      }))
      const total = Math.round(Object.values(result.days ?? {}).reduce((s, v) => s + v, 0) * 100) / 100
      round.answer =
        start +
        ' 至 ' +
        end +
        (mode === 'week'
          ? '，按周一至周日分组' +
            (/四周|4周/.test(question.text) ? '，含本周截至今天' : '，包含范围内的部分周') +
            '。'
          : '，按月分组。') +
        (result.total ? '合计 ' + quantity(metric, total) + '。' : '无记录。')
      round.records = rows
      round.metric = undefined
      if (/同比|环比|今年.*去年同期/.test(question.text)) {
        const year = !question.text.includes('环比'),
          other = comparePeriod(start, end, year)
        const prior = new URLSearchParams(params)
        prior.set('start', other.start)
        prior.set('end', other.end)
        const old = await repository.search(prior, signal)
        const baseline = Math.round(Object.values(old.days ?? {}).reduce((s, v) => s + v, 0) * 100) / 100
        round.answer +=
          ' ' +
          (year ? '同比' : '环比') +
          '（' +
          other.start +
          ' 至 ' +
          other.end +
          '）' +
          (old.total ? quantity(metric, baseline) : '无记录') +
          (old.total && result.total && baseline !== 0
            ? '，变化 ' + (((total - baseline) / Math.abs(baseline)) * 100).toFixed(1) + '%'
            : '')
      }
    }
    if (round.records.length && result.fuzzy && !round.answer.includes('相近'))
      round.answer = '相近匹配 · ' + round.answer
    rounds.push(round)
    previous = round
  }
  return rounds
}
