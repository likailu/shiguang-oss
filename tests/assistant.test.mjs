import { test } from 'node:test'
import assert from 'node:assert/strict'
import { draft, isNote, prompts, respond } from '../src/data/assistant.ts'
import { demo } from '../src/data/seed.ts'
import { day, sum, searchable } from '../src/data/utils.ts'

test('all nine example questions lead to source records', () => {
  const data = demo()
  for (const [text] of prompts) {
    const result = respond(text, data)
    assert.ok(result.records.length, text)
    assert.ok(result.records.every((r) => data.entries.includes(r)))
  }
})
test('capture, edit, and remove a coffee purchase', () => {
  const data = demo()
  const spend = () => sum(respond('近 30 天花了多少？', data).records, 'cost')
  assert.equal(spend(), 807.6)
  const q = '今天花了38元买咖啡'
  assert.equal(isNote(q), true)
  assert.equal(isNote('今天花了多少钱？'), false)
  const e = draft(q, data.categories)
  assert.equal(e.cost, 38)
  assert.equal(e.categoryId, 'wallet')
  assert.equal(e.date, day())
  data.entries.push(e)
  assert.equal(spend(), 38)
  e.cost = 40
  assert.equal(spend(), 40)
  assert.equal(sum(respond('今天买咖啡花了多少钱？', data).records, 'cost'), 40)
  data.entries.pop()
  assert.equal(spend(), 807.6)
})
test('use the paid amount, exclude a quote and avoid unsupported claims', () => {
  const data = demo()
  const e = draft('修空调，原报价260元，实付220元', data.categories)
  assert.equal(e.cost, 220)
  const match = respond('上次修空调找了谁？', data)
  assert.match(match.answer, /云师傅/)
  assert.match(respond('还有保修吗？', data, match).answer, /无法判断/)
  assert.equal(respond('这个月买奶茶花了多少钱？', data).records.length, 0)
})
test('running, subscriptions, previous month and monetary rounding', () => {
  const data = demo()
  const run = draft('昨天沿江跑了 5 公里，用时 32 分钟', data.categories)
  assert.equal(run.date, day(1))
  assert.equal(run.km, 5)
  assert.equal(run.metadata['用时（分钟）'], '32')
  const reply = respond('最近 7 天跑了多远？', data)
  assert.equal(sum(reply.records, 'km'), 18)
  assert.equal(respond('哪次跑得最远？', data, reply).records[0].km, 8)
  assert.equal(sum(respond('会员一共花了多少钱？', data).records, 'cost'), 193)
  const d = day().slice(0, 8) + '01'
  assert.ok(respond('上个月支出', data).records.every((r) => r.date < d))
  assert.equal(sum([{ cost: 0.1 }, { cost: 0.2 }], 'cost'), 0.3)
})
test('custom fields, tags and attachment names are searchable', () => {
  const data = demo(),
    e = draft('物品信息', data.categories)
  e.metadata['序列号'] = 'Test-0001'
  e.tags.push('收纳')
  e.files.push({ name: 'invoice.PDF' })
  const haystack = searchable(e, data.categories)
  for (const needle of ['序列号', 'test-0001', '收纳', 'invoice.pdf'])
    assert.ok(haystack.includes(needle))
})

test('separate refunds, reimbursements, transfers, and ambiguous costs from expenses', () => {
  const data = demo()
  const inputs = [
    ['昨天退回了 80 元', 'refund', 80],
    ['今天收到报销 300 元', 'income', 300],
    ['今天转账 1,200.50 元', 'transfer', 1200.5],
    ['预计购买 500 元', 'pending', 500],
    ['支付 150 元，退款 50 元', 'pending', 150],
    ['今天花了38元买咖啡', 'expense', 38],
  ]
  for (const [text, flow, cost] of inputs) {
    const record = draft(text, data.categories)
    assert.equal(record.flow, flow, text)
    assert.equal(record.cost, cost, text)
    data.entries.push(record)
  }
  const spend = respond('近 30 天花了多少？', data)
  assert.equal(spend.records.length, 1)
  assert.equal(sum(spend.records, 'cost'), 38)
  assert.equal(sum(respond('近 30 天收入多少？', data).records, 'income'), 300)
  assert.equal(sum(respond('近 30 天退款多少？', data).records, 'refund'), 80)
})
test('a new personal note switches the assistant out of sample preview', () => {
  const data = demo()
  assert.ok(respond('谁帮我修的空调？', data).records.length)
  data.entries.push(draft('钥匙在玄关', data.categories))
  assert.equal(respond('谁帮我修的空调？', data).records.length, 0)
  assert.equal(respond('近 30 天花了多少？', data).records.length, 0)
})
