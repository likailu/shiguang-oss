import { test } from 'node:test'
import assert from 'node:assert/strict'
import { questionParams } from '../src/data/answers.ts'
import { draft } from '../src/data/assistant.ts'
import { demo } from '../src/data/seed.ts'
test('follow-ups retain only unchanged constraints', () => {
  const query = (text, previous) =>
    questionParams({ text, at: '2026-12-19T12:00:00' }, demo(), 'personal', previous)
  const base = query('本月支出多少？')
  for (const [q, metric] of [
    ['那收入呢？', 'income'],
    ['其中退款多少？', 'refund'],
    ['那转账呢？', 'transfer'],
  ]) {
    const p = query(q, base)
    assert.equal(p.get('metric'), metric)
    assert.equal(p.get('start'), '2026-12-01')
    assert.equal(p.get('q'), null)
  }
  const coffee = query('其中咖啡花了多少？', base)
  assert.equal(coffee.get('q'), '咖啡')
  const nov = query('那上个月呢？', coffee)
  assert.equal(nov.get('metric'), 'cost')
  assert.equal(nov.get('q'), '咖啡')
  assert.equal(nov.get('end'), '2026-11-30')
})
test('recognize signed expenses and refunds', () => {
  for (const [text, amount, flow] of [
    ['实际付款260元', 260, 'expense'],
    ['退款金额：-20.00 元', 20, 'refund'],
    ['退款成功 ￥80.00', 80, 'refund'],
    ['支付成功\n-38.00', 38, 'expense'],
  ]) {
    const e = draft(text, demo().categories)
    assert.equal(e.cost, amount)
    assert.equal(e.flow, flow)
  }
})
import { copyFields } from '../src/data/copy.ts'
test('copy distinct order numbers and phone without splitting long IDs', () => {
  // Synthetic parser fixture, used only to check normalization.
  const phone = '14' + '0'.repeat(9)
  const spaced = [phone.slice(0, 3), phone.slice(3, 7), phone.slice(7)].join(' ')
  const items = copyFields(`订单编号 XY841127 电话 ${spaced} 订单号 XY841127 单号 QR928888`, {
    订单号: 'XY841127',
  })
  assert.deepEqual(
    items.map((v) => v.text),
    ['XY841127', 'QR928888', phone]
  )
})
