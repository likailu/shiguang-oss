import 'fake-indexeddb/auto'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { repository, changes, Conflict, Unauthorized } from '../src/data/repository.ts'
import { legacyRepository } from './legacy-fixture.ts'
import { demo } from '../src/data/seed.ts'

test('a new server gets the original 24 samples and a server revision', async (t) => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    calls.push([url, init.method ?? 'GET'])
    if (init.method === 'PUT') {
      const data = JSON.parse(init.body)
      assert.equal(data.revision, 0)
      assert.equal(data.entries.length, 24)
      assert.equal(init.headers['X-Shiguang'], '1')
      return Response.json({ revision: 1 })
    }
    return Response.json(null)
  })
  assert.equal((await repository.load()).revision, 1)
  assert.deepEqual(calls, [
    ['/api/workspace', 'GET'],
    ['/api/workspace', 'PUT'],
  ])
})
test('migrate old records and original files once, retaining local state', async (t) => {
  const old = await legacyRepository.load()
  const item = { id: 'file-1', name: '旧数据.txt', type: 'text/plain', size: 3 }
  old.entries[0].files.push(item)
  await legacyRepository.save(old, [{ ...item, blob: new Blob(['abc']) }])
  let stored
  let writes = 0
  t.mock.method(globalThis, 'fetch', async (_url, init) => {
    if (init.method !== 'PUT') return Response.json(stored ?? null)
    writes++
    const body = JSON.parse(init.body.get('payload'))
    assert.equal(body.revision, 0)
    assert.equal(await init.body.get('files').text(), 'abc')
    stored = { ...body, revision: 7 }
    return Response.json({ revision: 7 })
  })
  assert.equal((await repository.load()).revision, 7)
  assert.equal((await repository.load()).entries[0].files[0].name, item.name)
  assert.equal(writes, 1)
  assert.equal((await legacyRepository.load()).revision, 1)
  assert.equal(await (await legacyRepository.file(item.id)).text(), 'abc')
})
test('send only changed records, removals and affected lists', async (t) => {
  const before = demo()
  before.revision = 5
  const next = structuredClone(before)
  const removed = next.entries.pop()
  next.entries[1].favorite = !next.entries[1].favorite
  next.tags.push('新增')
  const delta = changes(before, next)
  assert.deepEqual(delta, {
    revision: 5,
    entries: [next.entries[1]],
    delete: [removed.id],
    tags: next.tags,
  })
  t.mock.method(globalThis, 'fetch', async (_url, init) => {
    assert.equal(init.method, 'PATCH')
    assert.deepEqual(JSON.parse(init.body), JSON.parse(JSON.stringify(delta)))
    return Response.json({ detail: 'conflict' }, { status: 409 })
  })
  await assert.rejects(repository.save(next, [], before), Conflict)
  assert.equal(next.revision, 5)
})
test('do not fall back to legacy storage after a session expires', async (t) => {
  t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ detail: '登录已失效' }, { status: 401 })
  )
  await assert.rejects(repository.load(), Unauthorized)
})
