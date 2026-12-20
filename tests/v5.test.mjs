import { test } from 'node:test'
import assert from 'node:assert/strict'
import { questionParams, answerThread } from '../src/data/answers.ts'
import { demo } from '../src/data/seed.ts'
import { bounds, calendar, groupDays, comparePeriod } from '../src/data/periods.ts'
import { repository } from '../src/data/repository.ts'
const at = '2026-12-19T12:00:00'
test('natural time groups include gaps, zero, and partial weeks', async () => {
  const text = '最近四周每周跑了多少公里？'
  const p = questionParams({ text, at }, demo(), 'personal')
  assert.equal(p.get('q'), null)
  assert.equal(p.get('start'), '2026-11-23')
  assert.equal(p.get('end'), '2026-12-19')
  assert.equal(p.get('metric'), 'km')
  const days = { '2026-12-01': 5, '2026-12-16': 0 }
  assert.deepEqual(
    groupDays(calendar(p.get('start'), p.get('end')), days, 'week').map((g) => g.value),
    [null, 5, null, 0]
  )
  const old = repository.search
  try {
    repository.search = async () => ({ revision: 1, entries: [], total: 2, sums: {}, days })
    const [round] = await answerThread(
      { questions: [{ text, at }] },
      demo(),
      'personal',
      false,
      new AbortController().signal
    )
    assert.equal(round.groups.length, 4)
    assert.deepEqual(
      round.groups.map((g) => g.label),
      ['无记录', '5 公里', '无记录', '0 公里']
    )
  } finally {
    repository.search = old
  }
})
test('rolling quarters, comparison windows and year boundaries', () => {
  assert.deepEqual(bounds('quarter', new Date(2026, 0, 11)), { start: '2025-10-01', end: '2025-12-31' })
  assert.deepEqual(comparePeriod('2024-01-01', '2024-02-29', true), {
    start: '2023-01-01',
    end: '2023-02-28',
  })
  assert.deepEqual(comparePeriod('2024-01-01', '2024-03-31', false), {
    start: '2023-10-01',
    end: '2023-12-31',
  })
  const p = questionParams({ text: '上季度按月支出多少？', at }, demo(), 'personal')
  assert.equal(p.get('q'), null)
  assert.equal(p.get('end'), '2026-09-30')
})
test('comparison with the same period last year keeps this year as the base', async () => {
  const text = '今年与去年同期支出对比'
  const old = repository.search
  const ranges = []
  try {
    repository.search = async (p) => {
      assert.equal(p.get('q'), null)
      ranges.push([p.get('start'), p.get('end')])
      return { revision: 1, entries: [], total: 1, sums: {}, days: { [p.get('start')]: 100 } }
    }
    const [reply] = await answerThread(
      { questions: [{ text, at }] },
      demo(),
      'personal',
      false,
      new AbortController().signal
    )
    assert.deepEqual(ranges, [
      ['2026-01-01', '2026-12-19'],
      ['2025-01-01', '2025-12-19'],
    ])
    assert.match(reply.answer, /同比/)
  } finally {
    repository.search = old
  }
})

test('order lookup, future dates and time limits on dossier answers', async () => {
  const data = demo()
  const query = (text) => questionParams({ text, at }, data, 'personal')
  assert.equal(query('查订单号 SG512345').get('q'), '订单号 SG512345')
  assert.equal(query('查一下书房空调今年的净支出').get('metric'), 'net')
  const p = query('未来30天到期的订阅')
  assert.equal(p.get('start'), '2026-12-19')
  assert.equal(p.get('end'), '2027-01-17')
  assert.equal(query('过去30天支出多少').get('start'), '2026-11-20')
  const old = repository.recall
  try {
    repository.recall = async (input) => {
      assert.equal(input.start, '2026-11-01')
      assert.equal(input.end, '2026-11-30')
      return { answer: '没有记录', entries: [], total: 0 }
    }
    const thread = (text) =>
      answerThread({ questions: [{ text, at }] }, data, 'personal', false, new AbortController().signal)
    assert.match((await thread('书房空调上个月花了多少'))[0].answer, /没有记录/)
    assert.match((await thread('未来30天到期的订阅'))[0].answer, /无法据此判断/)
  } finally {
    repository.recall = old
  }
})
