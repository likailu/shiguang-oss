import 'fake-indexeddb/auto'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { legacyRepository as repository, Conflict } from './legacy-fixture.ts'
import { unpack } from '../src/data/backup.ts'
import { uploads } from '../src/data/files.ts'
import { demo } from '../src/data/seed.ts'

test('new database, reload, stale writes and attachment cleanup', async () => {
  const data = await repository.load(),
    stale = await repository.load()
  assert.equal(data.entries.length, 24)
  const [upload] = uploads([new File(['demo'], 'note.txt', { type: 'text/plain' })])
  const { blob, ...file } = upload
  data.entries[0].files.push(file)
  data.entries[0].favorite = true
  await repository.save(data, [upload])
  const reloaded = await repository.load()
  assert.equal(reloaded.entries[0].favorite, true)
  assert.equal(await (await repository.file(file.id)).text(), 'demo')
  await assert.rejects(() => repository.save(stale), Conflict)
  reloaded.entries = []
  await repository.save(reloaded)
  await assert.rejects(() => repository.file(file.id))
  assert.equal((await repository.load()).entries.length, 0)
})
test('restore JSON with attachments and reject malformed imports before write', async () => {
  const data = demo()
  data.entries[0].files = [{ id: 'note', name: 'a.txt', size: 3, type: 'text/plain' }]
  const valid = unpack(JSON.stringify({ data, blobs: { note: btoa('abc') } }))
  assert.equal(await valid.uploads[0].blob.text(), 'abc')
  assert.throws(() => unpack(JSON.stringify({ data, blobs: {} })))
  assert.throws(() => unpack('{}'))
  data.entries[1].id = data.entries[0].id
  assert.throws(() => unpack(JSON.stringify({ data, blobs: { note: btoa('abc') } })))
})
